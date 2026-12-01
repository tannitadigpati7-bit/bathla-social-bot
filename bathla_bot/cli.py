from __future__ import annotations

import argparse
import datetime as dt
import logging
import sys
import traceback

from .config import env, load_config, load_dotenv_if_present
from .store import get_store

log = logging.getLogger("bathla_bot")


def _add_usage(store, llm, today: dt.date) -> dict:
    key = "usage:" + today.strftime("%Y-%m")
    cur = store.get_kv(key) or {}
    for k, v in llm.usage.items():
        cur[k] = cur.get(k, 0) + v
    store.set_kv(key, cur)
    return cur


def cmd_daily(cfg, store, llm, args) -> None:
    from .collectors import run_collectors
    from .scorer import score_items

    today = dt.date.today()
    items, status = run_collectors(cfg, llm)
    unique = {it.id: it for it in items}
    seen = store.existing_scores(list(unique))
    fresh = [it for it in unique.values() if seen.get(it.id) is None]  # new, or never scored
    scored = score_items(llm, fresh, cfg)
    log.info("Collected %d items, %d new, %d scored. Sources: %s", len(unique), len(fresh), scored, status)
    if args.dry_run:
        for it in sorted(fresh, key=lambda i: i.relevance or -1, reverse=True)[:15]:
            print("%3s  %-14s %s\n     %s" % (it.relevance, it.source, it.title, it.url))
        return
    store.upsert_items([it.to_row() for it in fresh])
    store.set_kv("last_collect_status", {"date": today.isoformat(), "status": status})
    _add_usage(store, llm, today)


def cmd_weekly(cfg, store, llm, args) -> None:
    from .report import (build_summary, email_bodies, ideas_rows, summary_rows, trends_rows, week_label)

    today = dt.date.today()
    since = (today - dt.timedelta(days=6)).isoformat()
    min_rel = int(cfg.get("scoring", {}).get("min_relevance_for_report", 50))
    rows = store.items_since(since, min_relevance=min_rel, limit=200)
    try:
        summary = build_summary(llm, rows)
    except Exception as e:  # the AI summary is a nice-to-have; raw trends must still reach the Sheet
        log.warning("build_summary failed, writing the Sheet without an AI headline: %s", e)
        summary = {"headline": "", "top_trends": [], "actions": [], "watch_out": ""}
    by_id = {r["id"]: r for r in rows}
    label = week_label(today)
    status = (store.get_kv("last_collect_status") or {}).get("status")
    usage = _add_usage(store, llm, today) if not args.dry_run else llm.usage

    if args.dry_run:
        text, _ = email_bodies(summary, by_id, "(sheet link)", usage, status)
        print(text)
        return

    from .gmail import Mailer
    from .google_auth import credentials
    from .sheets import Sheets

    creds = credentials()
    sheets = Sheets(creds, store, cfg)
    sid, url = sheets.ensure_workbook()
    sheets.write_tab(sid, "Summary", summary_rows(summary, by_id, label, status), header=False)
    sheets.write_tab(sid, "Trends", trends_rows(rows))
    sheets.write_tab(sid, "Ideas", ideas_rows(rows))
    if store.get_kv("last_archived_week") != label:  # retried runs for the same week must not duplicate the row
        sheets.append_rows(sid, "Archive", [[label, summary["headline"]]])
        store.set_kv("last_archived_week", label)
    store.set_kv("latest_summary", {"week": label, "summary": summary, "sheet_url": url})

    text, html = email_bodies(summary, by_id, url, usage, status)
    base = "%s - %s" % (cfg.get("email", {}).get("weekly_subject", "Weekly report"), today.strftime("%B %Y"))
    Mailer(creds, store, cfg).send(env("REPORT_TO", required=True), base, text, html,
                                   thread_key=today.strftime("%Y-%m"))  # one thread per month


def _target_month(arg: str, today: dt.date) -> tuple[int, int]:
    if arg and arg != "next":
        y, m = arg.split("-")
        return int(y), int(m)
    first_next = (today.replace(day=1) + dt.timedelta(days=32)).replace(day=1)
    return first_next.year, first_next.month


def cmd_monthly(cfg, store, llm, args) -> None:
    from .planner import plan_month, plan_rows

    today = dt.date.today()
    year, month = _target_month(args.month, today)
    plan = plan_month(llm, store, cfg, year, month, today)
    label = dt.date(year, month, 1).strftime("%B %Y")
    if args.dry_run:
        for p in plan["posts"]:
            print("%s %-9s %-8s %s" % (p["date"], p["pillar"], p["format"], p["hook"]))
        return
    _add_usage(store, llm, today)

    from .gmail import Mailer
    from .google_auth import credentials
    from .sheets import Sheets

    creds = credentials()
    sheets = Sheets(creds, store, cfg)
    sid, url = sheets.ensure_workbook()
    sheets.write_tab(sid, "Content plan", plan_rows(plan))
    n = len(plan["posts"])
    text = ("The content plan for %s is ready for your review: %d posts.\n\nOpen the 'Content plan' tab: %s\n\n"
            "Posts are marked 'Pending approval'. Nothing is published until you approve.\n\nBathla social media bot"
            % (label, n, url))
    Mailer(creds, store, cfg).send(env("APPROVER_EMAIL") or env("ALERT_EMAIL", required=True),
                                   "Content plan ready for approval: %s" % label, text)


def cmd_dashboard(cfg, store, llm, args) -> None:
    from .dashboard import render

    html = render(store, cfg)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(html)
    log.info("Wrote dashboard to %s", args.out)


def main(argv: list[str] | None = None) -> int:
    load_dotenv_if_present()
    p = argparse.ArgumentParser(prog="bathla_bot")
    p.add_argument("command", choices=["daily", "weekly", "monthly", "dashboard"])
    p.add_argument("--dry-run", action="store_true", help="Print results. Write nothing, send nothing.")
    p.add_argument("--month", default="next", help="monthly only: YYYY-MM or 'next'")
    p.add_argument("--out", default="docs/index.html", help="dashboard only: output HTML path")
    p.add_argument("--config", default=None)
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    cfg = load_config(args.config)
    store = get_store()

    if args.command == "dashboard":  # reads the store only, no AI key needed
        cmd_dashboard(cfg, store, None, args)
        return 0

    from .llm import LLM

    try:
        llm = LLM()
    except RuntimeError as e:  # e.g. GEMINI_API_KEY missing
        print("Setup problem: %s" % e, file=sys.stderr)
        return 2
    try:
        {"daily": cmd_daily, "weekly": cmd_weekly, "monthly": cmd_monthly}[args.command](cfg, store, llm, args)
    except Exception:
        err = traceback.format_exc()
        log.error(err)
        if not args.dry_run:
            try:  # tell the builder, not management
                from .gmail import Mailer
                from .google_auth import credentials

                Mailer(credentials(), store, cfg).alert("%s run failed" % args.command, err[-3000:])
            except Exception:
                log.error("Could not send the failure alert either.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
