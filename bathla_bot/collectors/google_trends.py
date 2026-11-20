from __future__ import annotations

import logging
from urllib.parse import quote

from ..models import Item, SourceUnavailable

log = logging.getLogger("bathla_bot")


def explore_url(q: str, geo: str) -> str:
    return "https://trends.google.com/trends/explore?q=%s&geo=%s&date=now%%207-d" % (quote(q), geo)


def collect(cfg: dict) -> list[Item]:
    """Uses pytrends, an unofficial library. Google can change things without notice, so failures here are
    reported and skipped instead of crashing the run."""
    try:
        from pytrends.request import TrendReq
    except ImportError:
        raise SourceUnavailable("pytrends not installed")

    gc = cfg.get("google_trends", {})
    geo = gc.get("geo", "IN")
    keywords = gc.get("keywords", [])
    cap = int(gc.get("max_items", 20))
    items: list[Item] = []
    py = TrendReq(hl="en-IN", tz=330)

    # Rising related searches for our keywords, five per request (Google's limit).
    for i in range(0, len(keywords), 5):
        group = keywords[i:i + 5]
        try:
            py.build_payload(group, geo=geo, timeframe="now 7-d")
            related = py.related_queries() or {}
        except Exception as e:
            log.warning("Google Trends request failed for %s: %s", group, e)
            continue
        for kw in group:
            df = (related.get(kw) or {}).get("rising")
            if df is None or len(df) == 0:
                continue
            for _, row in df.head(4).iterrows():
                q = str(row["query"])
                items.append(Item(source="google_trends", title=q, url=explore_url(q, geo),
                                  summary="Rising search related to '%s' in the last 7 days" % kw,
                                  metrics={"rising_value": str(row["value"])}))
    if not items:
        raise SourceUnavailable("Google Trends returned nothing (rate limited or blocked)")
    return items[:cap]
