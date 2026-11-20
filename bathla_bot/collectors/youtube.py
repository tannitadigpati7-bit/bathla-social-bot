from __future__ import annotations

import datetime as dt

import requests

from ..config import env
from ..models import Item, SourceUnavailable

API = "https://www.googleapis.com/youtube/v3"


def _get(path: str, params: dict) -> dict:
    r = requests.get(API + path, params=params, timeout=30)
    if r.status_code >= 300:
        raise SourceUnavailable("YouTube API error %s: %s" % (r.status_code, r.text[:200]))
    return r.json()


def _item(v: dict, why: str) -> Item:
    sn, st = v.get("snippet", {}), v.get("statistics", {})
    vid = v["id"] if isinstance(v["id"], str) else v["id"]["videoId"]
    return Item(source="youtube", title=sn.get("title", ""), url="https://www.youtube.com/watch?v=%s" % vid,
                summary="%s. %s" % (sn.get("channelTitle", ""), why),
                metrics={"views": int(st.get("viewCount", 0) or 0), "likes": int(st.get("likeCount", 0) or 0)})


def collect(cfg: dict) -> list[Item]:
    key = env("YOUTUBE_API_KEY")
    if not key:
        raise SourceUnavailable("YOUTUBE_API_KEY not set")
    yc = cfg.get("youtube", {})
    region = yc.get("region", "IN")
    items: list[Item] = []

    # Most popular "How-to & Style" videos in India right now (1 quota unit).
    data = _get("/videos", {"part": "snippet,statistics", "chart": "mostPopular", "regionCode": region,
                            "videoCategoryId": "26", "maxResults": 15, "key": key})
    for v in data.get("items", []):
        items.append(_item(v, "Most popular in How-to and Style, %s" % region))

    # Topic searches over the last 7 days (100 quota units each, so keep the list short).
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for q in yc.get("queries", []):
        res = _get("/search", {"part": "snippet", "q": q, "type": "video", "order": "viewCount",
                               "publishedAfter": since, "regionCode": region,
                               "maxResults": int(yc.get("max_results_per_query", 8)), "key": key})
        ids = [r["id"]["videoId"] for r in res.get("items", []) if r.get("id", {}).get("videoId")]
        if not ids:
            continue
        vids = _get("/videos", {"part": "snippet,statistics", "id": ",".join(ids), "key": key})
        for v in vids.get("items", []):
            items.append(_item(v, "Top this week for: %s" % q))
    return items
