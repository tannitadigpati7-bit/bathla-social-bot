import datetime as dt
import json

import pytest

from bathla_bot import cli
from bathla_bot.config import load_config
from bathla_bot.gmail import Mailer
from bathla_bot.models import Item
from bathla_bot.store import SQLiteStore


class SmartFake:
    """Fake Claude that answers like the real prompts expect, based on what it is sent."""
    fast, smart = "fast", "smart"

    def __init__(self):
        self.usage = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "web_searches": 0}
        self.scored_batches = 0

    def json_call(self, system, user, model=None, max_tokens=0):
        self.usage["calls"] += 1
        if user.startswith("Items:"):
            self.scored_batches += 1
            rows = json.loads(user[len("Items:\n"):])
            return [{"id": r["id"], "relevance": 80, "pillar": "education", "action": "Idea", "reason": "fits"}
                    for r in rows]
        if user.startswith("This week's items:"):
            rows = json.loads(user[len("This week's items:\n"):])
            return {"headline": "Ladder safety is trending.", "top_trends": [{"item_id": rows[0]["id"], "why": "Fits us."}],
                    "actions": ["Post a safety carousel"], "watch_out": ""}
        raise AssertionError("unexpected prompt")


@pytest.fixture
def cfg():
    return load_config()


@pytest.fixture
def store(tmp_path):
    return SQLiteStore(str(tmp_path / "t.db"))


class Args:
    dry_run = False
    month = "next"


def fake_collectors(monkeypatch, items):
    import bathla_bot.collectors as c
    monkeypatch.setattr(c, "run_collectors", lambda cfg, llm: (list(items), {"x": "ok: 2 items"}))


def test_daily_scores_stores_and_does_not_rescore(cfg, store, monkeypatch):
    items = [Item(source="youtube", title="Ladder hack", url="https://y/1"),
             Item(source="youtube", title="Shelf hack", url="https://y/2")]
    fake_collectors(monkeypatch, items)
    llm = SmartFake()
    cli.cmd_daily(cfg, store, llm, Args())
    rows = store.items_since(dt.date.today().isoformat())
    assert len(rows) == 2 and all(r["relevance"] == 80 for r in rows)
    assert store.get_kv("last_collect_status")["status"] == {"x": "ok: 2 items"}
    first_batches = llm.scored_batches
    cli.cmd_daily(cfg, store, llm, Args())  # same items again
    assert llm.scored_batches == first_batches, "already-scored items must not be scored (and paid for) twice"


def test_daily_dry_run_writes_nothing(cfg, store, monkeypatch, capsys):
    fake_collectors(monkeypatch, [Item(source="youtube", title="Ladder hack", url="https://y/1")])
    a = Args()
    a.dry_run = True
    cli.cmd_daily(cfg, store, SmartFake(), a)
    assert store.items_since("2000-01-01") == []
    assert "Ladder hack" in capsys.readouterr().out


def test_weekly_dry_run_builds_report_from_stored_items(cfg, store, capsys):
    it = Item(source="youtube", title="Ladder hack", url="https://y/1", relevance=90, pillar="education", action="x")
    store.upsert_items([it.to_row()])
    a = Args()
    a.dry_run = True
    cli.cmd_weekly(cfg, store, SmartFake(), a)
    out = capsys.readouterr().out
    assert "Ladder safety is trending." in out and "Ladder hack" in out and "https://y/1" in out


def test_target_month():
    assert cli._target_month("next", dt.date(2026, 11, 25)) == (2026, 12)
    assert cli._target_month("next", dt.date(2026, 12, 25)) == (2027, 1)
    assert cli._target_month("2027-03", dt.date(2026, 1, 1)) == (2027, 3)


# ---- Gmail threading across two sends, with a fake Gmail service ----
class _Exec:
    def __init__(self, v): self.v = v
    def execute(self): return self.v


class FakeGmail:
    def __init__(self): self.sent = []
    def users(self): return self
    def messages(self): return self
    def send(self, userId, body):
        self.sent.append(body)
        n = len(self.sent)
        return _Exec({"id": "g%d" % n, "threadId": "THREAD1"})
    def get(self, userId, id, format, metadataHeaders):
        return _Exec({"payload": {"headers": [{"name": "Message-ID", "value": "<%s@mail.gmail.com>" % id}]}})


def test_two_weekly_emails_share_one_thread(cfg, store):
    import base64, email
    m = object.__new__(Mailer)
    m.svc, m.store, m.cfg = FakeGmail(), store, cfg
    m.send("boss@example.com", "Weekly - Nov 2026", "one", "<p>one</p>", thread_key="2026-11")
    m.send("boss@example.com", "Weekly - Nov 2026", "two", "<p>two</p>", thread_key="2026-11")
    first, second = m.svc.sent
    assert "threadId" not in first and second["threadId"] == "THREAD1"
    msg = email.message_from_bytes(base64.urlsafe_b64decode(second["raw"]))
    assert msg["Subject"] == "Re: Weekly - Nov 2026"
    assert msg["In-Reply-To"] == "<g1@mail.gmail.com>" and "<g1@mail.gmail.com>" in msg["References"]
    m.send("boss@example.com", "Weekly - Dec 2026", "new month", None, thread_key="2026-12")
    assert "threadId" not in m.svc.sent[2], "a new month starts a new thread"
