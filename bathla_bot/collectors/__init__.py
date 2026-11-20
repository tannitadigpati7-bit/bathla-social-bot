from __future__ import annotations

import logging

from ..models import Item, SourceUnavailable

log = logging.getLogger("bathla_bot")


def run_collectors(cfg: dict, llm) -> tuple[list[Item], dict[str, str]]:
    """Run every collector. One failing source never stops the others.

    Returns (items, status) where status maps source name to 'ok: N items' or the reason it was skipped.
    """
    from . import google_trends, idea_scout, x_trends, youtube

    plan = [
        ("x", lambda: x_trends.collect(cfg)),
        ("google_trends", lambda: google_trends.collect(cfg)),
        ("youtube", lambda: youtube.collect(cfg)),
        ("idea_scout", lambda: idea_scout.collect(cfg, llm)),
    ]
    items: list[Item] = []
    status: dict[str, str] = {}
    for name, fn in plan:
        try:
            got = fn()
            items.extend(got)
            status[name] = "ok: %d items" % len(got)
        except SourceUnavailable as e:
            status[name] = "skipped: %s" % e
            log.warning("%s skipped: %s", name, e)
        except Exception as e:  # keep going, report it
            status[name] = "failed: %s" % str(e)[:200]
            log.exception("%s failed", name)
    return items, status
