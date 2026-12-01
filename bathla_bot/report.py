from __future__ import annotations

import datetime as dt
import html
import json

WRITING_RULES = ("Write like a sharp colleague reporting to their manager: short sentences, plain words, specifics. "
                 "No buzzwords, no hype, no exclamation marks, no 'in today's fast-paced world'.")

SYSTEM = """You write the weekly social media findings for Bathla's management.
""" + WRITING_RULES + """
You are given rated items from this week. Each has an id. Use only those ids. Do not add facts that are not in the data.

Reply with JSON only:
{"headline": "<one sentence on the main takeaway>",
 "top_trends": [{"item_id": "<id>", "why": "<one sentence on why it matters for Bathla>"}],   // up to 5
 "actions": ["<specific thing to do next week>"],                                              // 3 to 5
 "watch_out": "<one sentence on a risk or caveat, or empty string>"}"""


def week_label(today: dt.date) -> str:
    start = today - dt.timedelta(days=6)
    return "%s to %s" % (start.strftime("%d %b"), today.strftime("%d %b %Y"))


def build_summary(llm, items: list[dict]) -> dict:
    if not items:
        return {"headline": "Not enough usable data came in this week.", "top_trends": [], "actions": [], "watch_out": ""}
    payload = [{"id": i["id"], "source": i["source"], "title": i["title"], "relevance": i["relevance"],
                "pillar": i["pillar"], "idea": i["action"], "reason": i["reason"], "metrics": i["metrics"]}
               for i in items[:30]]
    reply = llm.json_call(SYSTEM, "This week's items:\n" + json.dumps(payload, ensure_ascii=False),
                          model=llm.smart, max_tokens=2500)
    known = {i["id"] for i in items}
    top = [t for t in (reply.get("top_trends") or []) if isinstance(t, dict) and t.get("item_id") in known][:5]
    return {"headline": str(reply.get("headline", "")).strip(),
            "top_trends": top,
            "actions": [str(a) for a in (reply.get("actions") or [])][:5],
            "watch_out": str(reply.get("watch_out", "") or "").strip()}


# ---------- Sheet rows ----------
def summary_rows(summary: dict, by_id: dict, label: str, status: dict | None) -> tuple[list[list], list[int]]:
    """Returns (rows, bold_row_indices). Each section is a bold title + a plain-English
    note of what it means, so anyone opening the Sheet cold can follow it without context."""
    rows: list[list] = []
    bold: list[int] = []

    def section(title: str, note: str) -> None:
        bold.append(len(rows))
        rows.append([title])
        rows.append([note])

    section("WEEK", "The 7-day period this report covers.")
    rows.append([label])
    rows.append([])

    section("HEADLINE", "The single biggest takeaway from this week's data.")
    rows.append([summary["headline"] or "(No AI headline this week - see Top trends below for the raw data.)"])
    rows.append([])

    section("TOP TRENDS", "What's trending that's relevant to Bathla, and why it matters.")
    rows.append(["Trend", "Why it matters", "Source link"])
    for t in summary["top_trends"]:
        it = by_id[t["item_id"]]
        rows.append([it["title"], t.get("why", ""), it["url"]])
    if not summary["top_trends"]:
        rows.append(["(Nothing scored high enough to report this week.)"])
    rows.append([])

    section("DO NEXT WEEK", "Specific actions for the team based on the above.")
    for a in summary["actions"]:
        rows.append(["- " + a])
    if not summary["actions"]:
        rows.append(["(No actions this week.)"])

    if summary["watch_out"]:
        rows.append([])
        section("WATCH OUT", "A risk or caveat to keep in mind.")
        rows.append([summary["watch_out"]])

    if status:
        rows.append([])
        section("DATA SOURCES THIS WEEK", "'ok' means it worked. Anything else needs a key or an approval - see below.")
        rows.append(["Source", "Status"])
        for k, v in status.items():
            rows.append([k, v])

    return rows, bold


def trends_rows(items: list[dict]) -> list[list]:
    head = ["Score", "Where", "Trend", "Pillar", "Idea for Bathla", "Why", "Source link"]
    return [head] + [[i["relevance"], i["source"], i["title"], i["pillar"], i["action"], i["reason"], i["url"]]
                     for i in items]


# ---------- Email ----------
def email_bodies(summary: dict, by_id: dict, sheet_url: str, usage: dict | None, status: dict | None) -> tuple[str, str]:
    esc = html.escape
    lines_t, lines_h = [], []
    for t in summary["top_trends"]:
        it = by_id[t["item_id"]]
        lines_t.append("- %s: %s\n  %s" % (it["title"], t.get("why", ""), it["url"]))
        lines_h.append('<li><a href="%s">%s</a>: %s</li>' % (esc(it["url"], quote=True), esc(it["title"]), esc(t.get("why", ""))))
    acts_t = "\n".join("- " + a for a in summary["actions"])
    acts_h = "".join("<li>%s</li>" % esc(a) for a in summary["actions"])
    foot = ""
    if usage:
        foot = "Claude usage this month: %d calls, %d web searches." % (usage.get("calls", 0), usage.get("web_searches", 0))
    skipped = [k for k, v in (status or {}).items() if not v.startswith("ok")]
    note = ("Not available this week: %s." % ", ".join(skipped)) if skipped else ""

    text = "Hello,\n\n%s\n\nWhat stood out:\n%s\n\nNext week:\n%s\n\n" % (
        summary["headline"], "\n".join(lines_t) or "- Nothing strong enough to report.", acts_t or "- No changes.")
    if summary["watch_out"]:
        text += "One caution: %s\n\n" % summary["watch_out"]
    text += "Full details in the sheet: %s\n\n%s\n%s\n\nBathla social media bot" % (sheet_url, note, foot)

    body = '<p>Hello,</p><p>%s</p><p><b>What stood out</b></p><ul>%s</ul><p><b>Next week</b></p><ul>%s</ul>' % (
        esc(summary["headline"]), "".join(lines_h) or "<li>Nothing strong enough to report.</li>",
        acts_h or "<li>No changes.</li>")
    if summary["watch_out"]:
        body += "<p>One caution: %s</p>" % esc(summary["watch_out"])
    body += '<p>Full details are in the <a href="%s">weekly sheet</a>.</p>' % esc(sheet_url, quote=True)
    body += '<p style="color:#71717a;font-size:12px">%s %s</p><p>Bathla social media bot</p>' % (esc(note), esc(foot))
    return text.strip(), body
