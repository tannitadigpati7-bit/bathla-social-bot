from __future__ import annotations

import calendar
import datetime as dt
import json

from .report import WRITING_RULES

DAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}

SYSTEM = """You plan one month of Instagram posts for an Indian aluminium household brand.
""" + WRITING_RULES + """

You get fixed slots. Each slot already has a date and a content pillar. Do not change them.
For every slot write one post. Use the trends and ideas provided when they genuinely fit, and cite them by id.
If nothing fits a slot, leave trend_ref empty and write a solid evergreen post. Never invent a trend or a statistic.
Spread formats. Do not repeat the same hook idea twice. Follow the brand voice.

Reply with a JSON array only, one element per slot:
{"date": "YYYY-MM-DD", "format": "<one of the allowed formats>", "hook": "<first line or first 3 seconds>",
 "caption_brief": "<2 sentences on what the caption says>", "visual_brief": "<one sentence on what we show>",
 "trend_ref": "<item id or empty string>"}"""


def month_slots(year: int, month: int, post_days: list[str]) -> list[dt.date]:
    wanted = {DAYS[d.lower()[:3]] for d in post_days}
    last = calendar.monthrange(year, month)[1]
    return [dt.date(year, month, d) for d in range(1, last + 1) if dt.date(year, month, d).weekday() in wanted]


def assign_pillars(n: int, shares: dict[str, int]) -> list[str]:
    """Spread pillars evenly across the month so the mix matches the targets and no pillar clumps."""
    counts = {p: 0 for p in shares}
    seq = []
    for i in range(n):
        best = max(shares, key=lambda p: shares[p] / 100 * (i + 1) - counts[p])
        counts[best] += 1
        seq.append(best)
    return seq


def occasions_in(cfg: dict, year: int, month: int) -> list[dict]:
    out = []
    for o in cfg.get("planning", {}).get("occasions", []):
        mm, dd = o["date"].split("-")
        if int(mm) == month:
            out.append({"date": dt.date(year, month, int(dd)).isoformat(), "name": o["name"]})
    return out


def validate_plan(slots: list[dict], reply, known_items: dict, formats: list[str]) -> list[dict]:
    """Merge the model's reply into the fixed slots. Missing or odd entries become visible placeholders."""
    by_date = {r.get("date"): r for r in reply if isinstance(r, dict)} if isinstance(reply, list) else {}
    posts = []
    for s in slots:
        r = by_date.get(s["date"], {})
        ref = r.get("trend_ref") if r.get("trend_ref") in known_items else ""
        fmt = r.get("format") if r.get("format") in formats else formats[0]
        ok = bool(r.get("hook"))
        item = known_items.get(ref) if ref else None
        posts.append({
            **s, "format": fmt,
            "hook": r.get("hook") or "Needs an idea",
            "caption_brief": r.get("caption_brief", ""), "visual_brief": r.get("visual_brief", ""),
            "based_on": item["title"] if item else "", "source_url": item["url"] if item else "",
            "status": "Pending approval" if ok else "Needs idea"})
    return posts


def plan_month(llm, store, cfg: dict, year: int, month: int, today: dt.date | None = None) -> dict:
    pc = cfg.get("planning", {})
    today = today or dt.date.today()
    dates = month_slots(year, month, pc.get("post_days", ["Mon", "Wed", "Fri", "Sat"]))
    pillars = assign_pillars(len(dates), cfg.get("pillars", {"education": 70, "solution": 20, "culture": 10}))
    slots = [{"date": d.isoformat(), "weekday": d.strftime("%a"), "pillar": p} for d, p in zip(dates, pillars)]

    since = (today - dt.timedelta(days=int(pc.get("trend_lookback_days", 30)))).isoformat()
    rows = store.items_since(since, min_relevance=int(cfg.get("scoring", {}).get("min_relevance_for_report", 50)),
                             limit=40)
    known = {r["id"]: r for r in rows}
    formats = pc.get("formats", ["reel", "carousel", "static", "story"])
    brand = cfg.get("brand", {})
    user = json.dumps({
        "brand": {"name": brand.get("name"), "about": brand.get("about"), "voice": brand.get("voice"),
                  "languages": brand.get("languages")},
        "month": "%04d-%02d" % (year, month), "allowed_formats": formats, "slots": slots,
        "occasions": occasions_in(cfg, year, month),
        "trends_and_ideas": [{"id": r["id"], "title": r["title"], "source": r["source"], "pillar": r["pillar"],
                              "idea": r["action"], "reason": r["reason"]} for r in rows]}, ensure_ascii=False)
    reply = llm.json_call(SYSTEM, user, model=llm.smart, max_tokens=6000)
    posts = validate_plan(slots, reply, known, formats)
    plan = {"month": "%04d-%02d" % (year, month), "generated_at": today.isoformat(), "posts": posts}
    store.save_plan(plan["month"], plan)
    return plan


def plan_rows(plan: dict) -> list[list]:
    head = ["Date", "Day", "Pillar", "Format", "Hook", "Caption brief", "Visual brief", "Based on", "Source link", "Status"]
    return [head] + [[p["date"], p["weekday"], p["pillar"], p["format"], p["hook"], p["caption_brief"],
                      p["visual_brief"], p["based_on"], p["source_url"], p["status"]] for p in plan["posts"]]
