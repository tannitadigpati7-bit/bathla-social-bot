import base64
import datetime as dt
import email
import json

import pytest

from bathla_bot import planner, report, scorer
from bathla_bot.collectors import idea_scout, x_trends, youtube
from bathla_bot.config import load_config
from bathla_bot.gmail import build_raw, thread_headers
from bathla_bot.llm import parse_json
from bathla_bot.models import Item, SourceUnavailable
from bathla_bot.sheets import clean
from bathla_bot.store import SQLiteStore


class FakeLLM:
    fast, smart = "fast", "smart"

    def __init__(self, json_reply=None, search_text="", urls=()):
        self.json_reply, self.search_text, self.urls = json_reply, search_text, set(urls)
        self.usage = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "web_searches": 0}
        self.seen_prompts = []

    def json_call(self, system, user, model=None, max_tokens=0):
        self.seen_prompts.append(user)
        if isinstance(self.json_reply, Exception):
            raise self.json_reply
        return self.json_reply

    def search_call(self, system, user, max_uses, model=None, max_tokens=0):
        return self.search_text, self.urls


@pytest.fixture
def cfg():
    return load_config()


@pytest.fixture
def store(tmp_path):
    return SQLiteStore(str(tmp_path / "t.db"))


# ---------- config / parsing ----------
def test_config_pillars_sum_to_100(cfg):
    assert sum(cfg["pillars"].values()) == 100


def test_config_rejects_bad_pillars(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("pillars: {a: 50, b: 20}\n")
    with pytest.raises(ValueError):
        load_config(p)


def test_parse_json_variants():
    assert parse_json('[{"a": 1}]') == [{"a": 1}]
    assert parse_json('Sure!\n```json\n{"a": 2}\n```') == {"a": 2}
    with pytest.raises(ValueError):
        parse_json("no json here")


# ---------- scorer ----------
def make_items(n=3):
    return [Item(source="youtube", title="T%d" % i, url="https://y.example/%d" % i) for i in range(n)]


def test_apply_scores_validates_and_clamps():
    items = make_items(3)
    reply = [
        {"id": items[0].id, "relevance": 250, "pillar": "Education", "action": "Do X", "reason": "r"},
        {"id": items[1].id, "relevance": "abc"},
        {"id": "unknown-id", "relevance": 90},
        {"id": items[2].id, "relevance": -5, "pillar": "bogus"},
    ]
    done = scorer.apply_scores(items, reply)
    assert done == 2
    assert items[0].relevance == 100 and items[0].pillar == "education"
    assert items[1].relevance is None
    assert items[2].relevance == 0 and items[2].pillar == ""


def test_scorer_never_sends_urls_to_model(cfg):
    items = make_items(2)
    llm = FakeLLM(json_reply=[])
    scorer.score_items(llm, items, cfg)
    assert "https://y.example" not in llm.seen_prompts[0]


def test_scorer_survives_a_failed_batch(cfg):
    items = make_items(2)
    scored = scorer.score_items(FakeLLM(json_reply=ValueError("bad json")), items, cfg)
    assert scored == 0 and all(i.relevance is None for i in items)


# ---------- idea scout ----------
def test_idea_scout_drops_urls_not_in_real_results(cfg):
    reply = json.dumps([
        {"title": "Real", "url": "https://real.example/a", "why_different": "w", "adapt": "a"},
        {"title": "Invented", "url": "https://made-up.example/x", "why_different": "w", "adapt": "a"},
        {"title": "", "url": "https://real.example/a"},
    ])
    items = idea_scout.collect(cfg, FakeLLM(search_text=reply, urls={"https://real.example/a"}))
    assert [i.title for i in items] == ["Real"]
    assert items[0].action == "a"


def test_idea_scout_bad_json_is_skipped_not_fatal(cfg):
    with pytest.raises(SourceUnavailable):
        idea_scout.collect(cfg, FakeLLM(search_text="sorry, no json"))


# ---------- collectors ----------
def test_x_requires_token(cfg, monkeypatch):
    monkeypatch.delenv("X_BEARER_TOKEN", raising=False)
    with pytest.raises(SourceUnavailable):
        x_trends.collect(cfg)


def test_x_respects_read_budget(cfg, monkeypatch):
    monkeypatch.setenv("X_BEARER_TOKEN", "tok")
    calls = []

    def fake_get(path, token, params=None):
        calls.append((path, params))
        if "trends" in path:
            return {"data": [{"trend_name": "#Ladder", "tweet_count": 5}]}
        n = params["max_results"]
        return {"data": [{"id": str(i), "text": "t%d" % i, "public_metrics": {"like_count": i}} for i in range(n)]}

    monkeypatch.setattr(x_trends, "_get", fake_get)
    cfg["x"]["max_reads_per_day"] = 30
    items = x_trends.collect(cfg)
    reads = sum(c[1]["max_results"] for c in calls if "search" in c[0])
    assert reads <= 30 + 10  # never more than one extra minimum-size request past the cap
    assert any(i.source == "x_trends" for i in items)
    assert all(i.url.startswith("https://x.com/") for i in items)


def test_youtube_requires_key(cfg, monkeypatch):
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    with pytest.raises(SourceUnavailable):
        youtube.collect(cfg)


# ---------- store ----------
def test_store_roundtrip(store):
    items = make_items(3)
    items[0].relevance = 80
    items[1].relevance = 40
    store.upsert_items([i.to_row() for i in items])
    top = store.items_since(dt.date.today().isoformat(), min_relevance=50)
    assert [t["id"] for t in top] == [items[0].id]
    seen = store.existing_scores([i.id for i in items])
    assert seen[items[0].id] == 80 and seen[items[2].id] is None
    store.set_kv("k", {"a": 1})
    assert store.get_kv("k") == {"a": 1} and store.get_kv("missing") is None


# ---------- planner ----------
def test_pillar_mix_is_close_to_target():
    seq = planner.assign_pillars(16, {"education": 70, "solution": 20, "culture": 10})
    assert len(seq) == 16
    assert seq.count("education") in (11, 12) and seq.count("solution") == 3 and seq.count("culture") in (1, 2)


def test_pillar_mix_has_no_empty_or_clumped_pillar():
    seq = planner.assign_pillars(8, {"education": 70, "solution": 20, "culture": 10})
    assert set(seq) == {"education", "solution", "culture"}
    assert "culturecultureculture" not in "".join(seq)


def test_month_slots_use_configured_weekdays():
    dates = planner.month_slots(2026, 12, ["Mon", "Wed", "Fri", "Sat"])
    assert dates and all(d.month == 12 and d.weekday() in (0, 2, 4, 5) for d in dates)


def test_validate_plan_fills_gaps_and_blocks_fake_trend_refs():
    slots = [{"date": "2026-12-02", "weekday": "Wed", "pillar": "education"},
             {"date": "2026-12-04", "weekday": "Fri", "pillar": "culture"}]
    known = {"abc": {"title": "Real trend", "url": "https://t.example"}}
    reply = [{"date": "2026-12-02", "format": "hologram", "hook": "H", "trend_ref": "zzz"}]
    posts = planner.validate_plan(slots, reply, known, ["reel", "carousel"])
    assert posts[0]["format"] == "reel" and posts[0]["source_url"] == "" and posts[0]["status"] == "Pending approval"
    assert posts[1]["status"] == "Needs idea" and posts[1]["hook"] == "Needs an idea"
    good = planner.validate_plan(slots[:1], [{"date": "2026-12-02", "format": "reel", "hook": "H", "trend_ref": "abc"}],
                                 known, ["reel"])
    assert good[0]["source_url"] == "https://t.example"


def test_plan_month_end_to_end(cfg, store):
    seed = Item(source="x_trends", title="Winter cleaning", url="https://x.com/search?q=w", relevance=90,
                pillar="education", action="Show a 3-step ladder safety tip")
    store.upsert_items([seed.to_row()])
    slots = planner.month_slots(2026, 12, cfg["planning"]["post_days"])
    reply = [{"date": d.isoformat(), "format": "reel", "hook": "Hook %s" % d, "caption_brief": "c", "visual_brief": "v",
              "trend_ref": seed.id} for d in slots]
    llm = FakeLLM(json_reply=reply)
    plan = planner.plan_month(llm, store, cfg, 2026, 12, dt.date(2026, 11, 25))
    assert "Christmas" in llm.seen_prompts[0] and seed.id in llm.seen_prompts[0]
    assert len(plan["posts"]) == len(slots)
    pillars = [p["pillar"] for p in plan["posts"]]
    assert pillars.count("education") > pillars.count("solution") > 0
    assert store.get_plan("2026-12")["month"] == "2026-12"
    rows = planner.plan_rows(plan)
    assert rows[0][0] == "Date" and len(rows) == len(slots) + 1


def test_occasions_are_passed_to_the_planner(cfg):
    occ = planner.occasions_in(cfg, 2026, 12)
    assert occ == [{"date": "2026-12-25", "name": "Christmas"}]


# ---------- report ----------
def test_summary_drops_unknown_item_ids():
    items = [{"id": "a", "source": "youtube", "title": "A", "relevance": 90, "pillar": "education", "action": "x",
              "reason": "r", "metrics": {}, "url": "https://a"}]
    llm = FakeLLM(json_reply={"headline": "H", "top_trends": [{"item_id": "a", "why": "w"}, {"item_id": "ghost", "why": "x"}],
                              "actions": ["Do it"], "watch_out": ""})
    s = report.build_summary(llm, items)
    assert [t["item_id"] for t in s["top_trends"]] == ["a"]


def test_summary_with_no_items_does_not_call_the_model():
    llm = FakeLLM(json_reply=RuntimeError("must not be called"))
    s = report.build_summary(llm, [])
    assert "Not enough" in s["headline"]


def test_email_html_escapes_scraped_text():
    summary = {"headline": "H", "top_trends": [{"item_id": "a", "why": "<script>alert(1)</script>"}],
               "actions": ["<b>x</b>"], "watch_out": ""}
    by_id = {"a": {"title": "<img src=x onerror=1>", "url": 'https://a.example/"><script>'}}
    text, html = report.email_bodies(summary, by_id, "https://sheet", {"calls": 1, "web_searches": 2}, {"x": "skipped: no key"})
    assert "<script>" not in html and "<img" not in html
    assert "Not available this week: x." in text


# ---------- gmail threading ----------
def test_first_email_has_no_threading_headers():
    h = thread_headers(None, "Weekly - Nov 2026")
    assert h == {"subject": "Weekly - Nov 2026", "in_reply_to": None, "references": None, "thread_id": None}


def test_later_emails_reply_in_the_same_thread():
    state = {"thread_id": "T1", "subject": "Weekly - Nov 2026", "message_ids": ["<a@x>", "<b@x>"]}
    h = thread_headers(state, "ignored")
    assert h["subject"] == "Re: Weekly - Nov 2026" and h["thread_id"] == "T1"
    assert h["in_reply_to"] == "<b@x>" and h["references"] == "<a@x> <b@x>"
    state["subject"] = "Re: Weekly - Nov 2026"
    assert thread_headers(state, "x")["subject"] == "Re: Weekly - Nov 2026"  # no 'Re: Re:'


def test_build_raw_sets_headers_and_both_bodies():
    raw = build_raw("boss@example.com", "Re: S", "plain", "<p>html</p>", "<b@x>", "<a@x> <b@x>")
    msg = email.message_from_bytes(base64.urlsafe_b64decode(raw))
    assert msg["To"] == "boss@example.com" and msg["In-Reply-To"] == "<b@x>" and msg["References"] == "<a@x> <b@x>"
    assert {p.get_content_type() for p in msg.walk()} >= {"text/plain", "text/html"}


# ---------- sheets ----------
def test_sheet_values_are_plain_strings_or_numbers():
    rows = clean([["=HYPERLINK(\"http://evil\")", None, 5, 2.5, ["list"]]])
    assert rows == [["=HYPERLINK(\"http://evil\")", "", 5, 2.5, "['list']"]]  # written RAW, so never executed
