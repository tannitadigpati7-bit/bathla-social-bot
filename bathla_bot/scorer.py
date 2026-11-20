from __future__ import annotations

import json
import logging

from .models import Item

log = logging.getLogger("bathla_bot")
PILLARS = {"education", "solution", "culture"}

SYSTEM = """You rate social media trends and ideas for an Indian aluminium household brand.

Brand: {name}
About: {about}
Voice: {voice}
Content pillars: education (tips, how-tos, safety), solution (product solving a real problem), culture (relatable humour and emotion).

For each item return one rating. Judge how useful it is for brand-awareness content on Instagram.
Celebrity gossip, sport results, politics and news noise score low unless there is a clean, tasteful link to home life.
Do not invent facts about an item. Use only the fields you are given.

Reply with a JSON array only, one element per item:
{{"id": "<same id>", "relevance": <0-100>, "pillar": "education|solution|culture|none",
 "action": "<one concrete post idea, or empty string>", "reason": "<under 20 words>"}}"""


def apply_scores(items: list[Item], reply) -> int:
    """Copy validated scores onto items. Anything missing or malformed is left unscored. Returns count scored."""
    by_id = {it.id: it for it in items}
    done = 0
    for r in reply if isinstance(reply, list) else []:
        if not isinstance(r, dict) or r.get("id") not in by_id:
            continue
        try:
            rel = int(round(float(r.get("relevance"))))
        except (TypeError, ValueError):
            continue
        it = by_id[r["id"]]
        it.relevance = max(0, min(100, rel))
        p = str(r.get("pillar", "")).lower().strip()
        it.pillar = p if p in PILLARS else ""
        it.action = (str(r.get("action") or "").strip() or it.action)[:400]
        it.reason = str(r.get("reason") or "").strip()[:200]
        done += 1
    return done


def score_items(llm, items: list[Item], cfg: dict) -> int:
    sc = cfg.get("scoring", {})
    size = int(sc.get("batch_size", 25))
    items = items[: int(sc.get("max_items_scored_per_run", 80))]
    brand = cfg.get("brand", {})
    system = SYSTEM.format(name=brand.get("name", ""), about=brand.get("about", ""), voice=brand.get("voice", ""))
    total = 0
    for i in range(0, len(items), size):
        chunk = items[i:i + size]
        payload = [{"id": it.id, "source": it.source, "title": it.title, "summary": it.summary[:200],
                    "metrics": it.metrics} for it in chunk]
        try:
            reply = llm.json_call(system, "Items:\n" + json.dumps(payload, ensure_ascii=False), model=llm.fast,
                                  max_tokens=4000)
            total += apply_scores(chunk, reply)
        except Exception as e:  # one bad batch must not lose the run
            log.warning("Scoring batch %d failed: %s", i // size, e)
    return total
