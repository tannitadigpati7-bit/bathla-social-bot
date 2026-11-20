from __future__ import annotations

import datetime as dt
import hashlib
from dataclasses import asdict, dataclass, field


def make_id(source: str, key: str) -> str:
    return hashlib.sha1(("%s|%s" % (source, key)).lower().encode("utf-8")).hexdigest()[:16]


@dataclass
class Item:
    """One thing the bot noticed: a trend, a video, a post, an idea.

    The URL always comes from the collector (or a verified search result),
    never from the language model. That is how every report line keeps a real source.
    """

    source: str
    title: str
    url: str
    summary: str = ""
    metrics: dict = field(default_factory=dict)
    run_date: str = ""
    relevance: int | None = None
    pillar: str = ""
    action: str = ""
    reason: str = ""
    id: str = ""

    def __post_init__(self) -> None:
        self.title = (self.title or "").strip()[:300]
        self.summary = (self.summary or "").strip()[:500]
        if not self.run_date:
            self.run_date = dt.date.today().isoformat()
        if not self.id:
            self.id = make_id(self.source, self.url or self.title)

    def to_row(self) -> dict:
        return asdict(self)


class SourceUnavailable(Exception):
    """A collector could not run (missing key, API error). The run continues without it."""
