from __future__ import annotations

import logging

from ..llm import parse_json
from ..models import Item, SourceUnavailable

log = logging.getLogger("bathla_bot")

SYSTEM = """You scout creative social media ideas for an Indian aluminium household brand.
Search the web and find real examples. Never invent an example or a URL.
Reply with a JSON array only. Each element:
{"title": "...", "url": "...", "why_different": "one sentence on what makes it creative or unexpected",
 "adapt": "one concrete way Bathla could adapt the idea for Instagram"}
Return 5 to 8 elements. Only include a URL that came from your search results."""


def collect(cfg: dict, llm) -> list[Item]:
    sc = cfg.get("idea_scout", {})
    brand = cfg.get("brand", {})
    user = ("Brand: %s\nAbout: %s\nVoice: %s\n\nFocus: %s\n\nFind what is working or surprising right now. "
            "Look beyond ladder competitors: any brand, creator or industry doing something worth borrowing.") % (
        brand.get("name", ""), brand.get("about", ""), brand.get("voice", ""), sc.get("focus", ""))
    text, real_urls = llm.search_call(SYSTEM, user, max_uses=int(sc.get("max_web_searches", 6)))
    try:
        rows = parse_json(text)
    except ValueError:
        raise SourceUnavailable("idea scout reply was not valid JSON")
    items: list[Item] = []
    dropped = 0
    for r in rows if isinstance(rows, list) else []:
        url, title = (r or {}).get("url", ""), (r or {}).get("title", "")
        if not url or not title or url not in real_urls:
            dropped += 1  # not in the search results the API actually returned: treat as invented
            continue
        items.append(Item(source="idea_scout", title=title, url=url,
                          summary=r.get("why_different", ""), action=r.get("adapt", "")))
    if dropped:
        log.warning("idea scout dropped %d items whose URL was not in the real search results", dropped)
    return items
