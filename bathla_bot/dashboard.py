from __future__ import annotations

import datetime as dt
import html as htmlmod
from string import Template

PILLAR_COLOR = {"education": "var(--edu)", "solution": "var(--sol)", "culture": "var(--cul)"}
TARGET = {"education": 70, "solution": 20, "culture": 10}
STATUS_DOT = {"ok": "var(--good)"}  # anything not starting with "ok" renders as skipped/failed


def esc(s) -> str:
    return htmlmod.escape(str(s or ""))


def _stat(n, label: str) -> str:
    return '<div class="stat"><div class="n">%s</div><div class="l">%s</div></div>' % (esc(n), esc(label))


def _pillar_bar(items: list[dict]) -> str:
    counts = {"education": 0, "solution": 0, "culture": 0}
    for it in items:
        if it.get("pillar") in counts:
            counts[it["pillar"]] += 1
    total = sum(counts.values()) or 1
    rows = []
    for p in ("education", "solution", "culture"):
        pct = round(counts[p] / total * 100)
        rows.append(
            '<div class="prow"><div class="pname">%s</div>'
            '<div class="ptrack"><div class="pfill" style="width:%d%%;background:%s"></div>'
            '<div class="ptarget" style="left:%d%%"></div></div>'
            '<div class="pval">%d items &middot; %d%%</div></div>'
            % (p.capitalize(), pct, PILLAR_COLOR[p], TARGET[p], counts[p], pct)
        )
    return "".join(rows)


def _trend_card(it: dict) -> str:
    pillar = it.get("pillar") or "none"
    color = PILLAR_COLOR.get(pillar, "var(--ink-muted)")
    return (
        '<div class="trend"><div class="score">%s</div><div style="min-width:0">'
        '<div class="top"><span class="pill" style="background:%s">%s</span><span class="src">%s</span></div>'
        '<p class="ttitle">%s</p><p class="tidea">%s</p><p class="twhy">%s</p>'
        '<a class="tlink" href="%s" target="_blank" rel="noopener">View source &#8599;</a></div></div>'
        % (esc(it.get("relevance", "")), color, esc(pillar), esc(it.get("source", "")),
           esc(it.get("title", "")), esc(it.get("action", "")), esc(it.get("reason", "")),
           esc(it.get("url", "#")))
    )


def _source_row(name: str, msg: str) -> str:
    dot = STATUS_DOT.get("ok") if msg.startswith("ok") else ("var(--warn)" if "skipped" in msg else "var(--bad)")
    return ('<div class="srow"><span class="dot" style="background:%s"></span>'
            '<div style="min-width:0"><div class="name">%s</div><div class="msg">%s</div></div></div>'
            % (dot, esc(name), esc(msg)))


def _cal_card(p: dict) -> str:
    pillar = p.get("pillar") or "none"
    color = PILLAR_COLOR.get(pillar, "var(--ink-muted)")
    return ('<div class="calcard"><div class="caldate">%s, %s</div><div class="calhook">%s</div>'
            '<div class="calmeta"><span class="pill" style="background:%s">%s</span> &middot; %s</div></div>'
            % (esc(p.get("weekday", "")), esc(p.get("date", "")), esc(p.get("hook", "")),
               color, esc(pillar), esc(p.get("format", ""))))


def render(store, cfg: dict) -> str:
    today = dt.date.today()
    since = (today - dt.timedelta(days=6)).isoformat()
    min_rel = int(cfg.get("scoring", {}).get("min_relevance_for_report", 50))
    items = store.items_since(since, min_relevance=min_rel, limit=10)

    latest = store.get_kv("latest_summary") or {}
    week_label = latest.get("week", "")
    summary = latest.get("summary", {}) or {}
    headline = summary.get("headline", "No summary yet - the weekly job hasn't run successfully this week.")
    actions = summary.get("actions", [])
    watch_out = summary.get("watch_out", "")

    status = (store.get_kv("last_collect_status") or {}).get("status", {})
    ok_sources = sum(1 for v in status.values() if v.startswith("ok"))

    next_month = (today.replace(day=1) + dt.timedelta(days=32)).replace(day=1)
    plan = store.get_plan(next_month.strftime("%Y-%m")) or store.get_plan(today.strftime("%Y-%m"))
    cal_html = "".join(_cal_card(p) for p in (plan or {}).get("posts", [])[:12]) or \
        '<p class="empty">No content plan generated yet this month.</p>'
    plan_month_label = (plan or {}).get("month", "")

    top_score = max((it.get("relevance") or 0 for it in items), default=0)
    sources_html = "".join(_source_row(k, v) for k, v in status.items()) or '<p class="empty">No run yet.</p>'
    missing = [k for k, v in status.items() if "skipped" in v or "failed" in v]
    missing_note = ""
    if missing:
        missing_note = ('<div class="watch" style="margin-top:14px"><b>Not connected:</b> %s &mdash; '
                        "these need a paid API key and/or platform approval before they can run." %
                        esc(", ".join(missing)))
        missing_note += "</div>"

    gen_time = dt.datetime.now().strftime("%d %b %Y, %H:%M")

    return Template(TEMPLATE).substitute({
        "gen_time": esc(gen_time),
        "week_label": esc(week_label or "this week"),
        "headline": esc(headline),
        "stat_items": _stat(len(items), "items this week"),
        "stat_top": _stat(top_score, "top relevance score"),
        "stat_sources": _stat("%d/%d" % (ok_sources, len(status) or 4), "sources healthy"),
        "stat_month": _stat(plan_month_label or "-", "content plan month"),
        "pillar_bar": _pillar_bar(items),
        "trends": "".join(_trend_card(it) for it in items) or '<p class="empty">No scored trends this week yet.</p>',
        "actions": "".join("<li>%s</li>" % esc(a) for a in actions) or "<li>No actions yet.</li>",
        "watch_out": ('<div class="watch"><b>Watch out:</b> %s</div>' % esc(watch_out)) if watch_out else "",
        "calendar": cal_html,
        "sources": sources_html,
        "missing_note": missing_note,
    })


TEMPLATE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Bathla Social Trends</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@500;600;700&family=Inter:wght@400;500;600&display=swap">
<style>
:root{
  --bg:#efe9e2; --surface:#ffffff; --surface-2:#e4dcd1; --line:#d9cfc2;
  --ink:#332c26; --ink-muted:#756a5f; --accent:#9c6b7a;
  --edu:#4c6b8a; --sol:#b07d3a; --cul:#8b5a7c;
  --good:#4c7a5b; --warn:#b38a2e; --bad:#b0473f;
  color-scheme: light;
}
@media (prefers-color-scheme: dark){
  :root{ --bg:#211d1a; --surface:#2b2621; --surface-2:#363028; --line:#453d34;
    --ink:#ece6dd; --ink-muted:#a89c8d; --accent:#c98fa0;
    --edu:#7fa3c9; --sol:#d9a257; --cul:#c98fbe;
    --good:#7fb894; --warn:#dcb45e; --bad:#d97a6c; color-scheme: dark; }
}
*{box-sizing:border-box}
body{background:var(--bg);color:var(--ink);margin:0;font-family:'Inter',system-ui,sans-serif;padding:0 16px}
h1,h2{font-family:'Space Grotesk',system-ui,sans-serif}
.wrap{max-width:980px;margin:0 auto;padding:32px 0 56px}
.eyebrow{font-size:.75rem;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-muted)}
h1{font-size:clamp(1.6rem,3.6vw,2.3rem);margin:2px 0 4px}
.sub{color:var(--ink-muted);font-size:.92rem;margin:0 0 28px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:2px;background:var(--line);border:1px solid var(--line);border-radius:14px;overflow:hidden;margin-bottom:28px}
.stat{background:var(--surface);padding:18px}
.stat .n{font-family:'Space Grotesk',sans-serif;font-size:1.9rem}
.stat .l{font-size:.78rem;color:var(--ink-muted);margin-top:2px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:14px;padding:20px 22px;margin-bottom:22px}
.card h2{font-size:1.02rem;margin:0 0 4px}
.card .hint{color:var(--ink-muted);font-size:.85rem;margin:0 0 16px}
.headline{background:var(--surface);border:1px solid var(--line);border-left:4px solid var(--accent);border-radius:12px;padding:18px 22px;margin-bottom:22px}
.headline p{margin:6px 0 0;font-size:1.05rem;line-height:1.5}
.prow{display:grid;grid-template-columns:90px 1fr 110px;gap:12px;align-items:center;margin-bottom:10px}
.pname{font-size:.85rem;color:var(--ink-muted)}
.ptrack{position:relative;height:10px;background:var(--surface-2);border-radius:999px}
.pfill{height:100%;border-radius:999px}
.ptarget{position:absolute;top:-4px;width:2px;height:18px;background:var(--ink-muted);opacity:.6}
.pval{font-size:.82rem;color:var(--ink-muted);text-align:right}
.trend{display:grid;grid-template-columns:52px 1fr;gap:16px;padding:14px 0;border-top:1px solid var(--line)}
.trend:first-of-type{border-top:none}
.score{font-family:'Space Grotesk',sans-serif;font-size:1.3rem;text-align:center;align-self:start;background:var(--surface-2);border-radius:10px;padding:6px 0}
.top{display:flex;gap:8px;align-items:center;margin-bottom:4px}
.pill{font-size:.72rem;padding:2px 9px;border-radius:999px;color:#fff;text-transform:capitalize}
.src{font-size:.75rem;color:var(--ink-muted)}
.ttitle{font-weight:600;margin:0 0 4px}
.tidea{font-size:.88rem;margin:0 0 3px}
.twhy{font-size:.82rem;color:var(--ink-muted);margin:0}
.tlink{font-size:.78rem;color:var(--accent);text-decoration:none}
.actions{margin:0;padding-left:1.1em}
.actions li{margin-bottom:8px;line-height:1.5}
.watch{background:var(--surface-2);border-radius:10px;padding:12px 16px;font-size:.85rem;color:var(--ink-muted);margin-top:14px}
.srcgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px}
.srow{display:flex;gap:10px;padding:10px 12px;background:var(--surface-2);border-radius:10px}
.dot{width:9px;height:9px;border-radius:50%;flex:none;margin-top:4px}
.srow .name{font-weight:600;font-size:.85rem;text-transform:capitalize}
.srow .msg{font-size:.76rem;color:var(--ink-muted)}
.calgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px}
.calcard{background:var(--surface-2);border-radius:10px;padding:12px 14px}
.caldate{font-size:.74rem;color:var(--ink-muted);text-transform:uppercase}
.calhook{font-weight:600;font-size:.88rem;margin:4px 0}
.calmeta{font-size:.75rem;color:var(--ink-muted)}
.empty{color:var(--ink-muted);font-size:.88rem;font-style:italic}
footer{margin-top:30px;padding-top:18px;border-top:1px solid var(--line);font-size:.78rem;color:var(--ink-muted)}
</style></head>
<body><div class="wrap">
  <div class="eyebrow">Bathla Aluminium &middot; Social Trends Bot</div>
  <h1>This week's trend read</h1>
  <p class="sub">Week of <b>$week_label</b> &middot; live from the bot's real runs &middot; last generated $gen_time</p>

  <div class="stats">$stat_items$stat_top$stat_sources$stat_month</div>

  <div class="headline"><div class="eyebrow">Headline</div><p>$headline</p></div>

  <div class="card">
    <h2>Content pillar mix</h2>
    <p class="hint">Target is 70/20/10 (Education/Solution/Culture). Tick marks show the target.</p>
    $pillar_bar
  </div>

  <div class="card">
    <h2>Top trends, ranked by relevance</h2>
    <p class="hint">Each item is scored 0-100 by Gemini against Bathla's brand, voice and content pillars.</p>
    $trends
  </div>

  <div class="card">
    <h2>Do next week</h2>
    <ul class="actions">$actions</ul>
    $watch_out
  </div>

  <div class="card">
    <h2>Content plan</h2>
    <div class="calgrid">$calendar</div>
  </div>

  <div class="card">
    <h2>Source health this run</h2>
    <div class="srcgrid">$sources</div>
    $missing_note
  </div>

  <footer>Auto-generated from the bot's real data after every run. Not a mockup.</footer>
</div></body></html>
"""
