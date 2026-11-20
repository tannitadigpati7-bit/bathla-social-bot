from __future__ import annotations

from urllib.parse import quote

import requests

from ..config import env
from ..models import Item, SourceUnavailable

API = "https://api.x.com/2"


def _get(path: str, token: str, params: dict | None = None) -> dict:
    r = requests.get(API + path, params=params, headers={"Authorization": "Bearer " + token}, timeout=30)
    if r.status_code == 402 or r.status_code == 429:
        raise SourceUnavailable("X API refused the request (%s). Check credits and rate limits." % r.status_code)
    if r.status_code >= 300:
        raise SourceUnavailable("X API error %s: %s" % (r.status_code, r.text[:200]))
    return r.json()


def search_url(q: str) -> str:
    return "https://x.com/search?q=%s" % quote(q)


def collect(cfg: dict) -> list[Item]:
    token = env("X_BEARER_TOKEN")
    if not token:
        raise SourceUnavailable("X_BEARER_TOKEN not set")
    xc = cfg.get("x", {})
    items: list[Item] = []

    # 1) What is trending in India right now (one cheap call).
    data = _get("/trends/by/woeid/%s" % xc.get("woeid", 23424848), token, {"max_trends": 30})
    for t in data.get("data", []) or []:
        name = t.get("trend_name") or t.get("name")
        if not name:
            continue
        items.append(Item(source="x_trends", title=name, url=search_url(name),
                          summary="Trending on X in India",
                          metrics={"post_count": t.get("tweet_count")}))

    # 2) Niche keyword searches, capped by a hard daily read budget.
    budget = int(xc.get("max_reads_per_day", 100))
    queries = xc.get("queries", [])
    per_query = max(10, budget // max(len(queries), 1)) if queries else 0
    for q in queries:
        if budget < 10:  # the API needs max_results >= 10
            break
        n = min(per_query, budget, 100)
        data = _get("/tweets/search/recent", token, {
            "query": '%s -is:retweet lang:en' % q, "max_results": n,
            "tweet.fields": "public_metrics,created_at"})
        tweets = data.get("data", []) or []
        budget -= max(len(tweets), 1)
        tweets.sort(key=lambda t: sum((t.get("public_metrics") or {}).get(k, 0)
                                      for k in ("like_count", "retweet_count", "reply_count", "quote_count")),
                    reverse=True)
        for t in tweets[:3]:
            items.append(Item(source="x_search", title=t.get("text", "")[:200].replace("\n", " "),
                              url="https://x.com/i/status/%s" % t["id"],
                              summary="Top recent post for: %s" % q,
                              metrics=t.get("public_metrics") or {}))
    return items
