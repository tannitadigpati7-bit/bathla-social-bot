from __future__ import annotations

from ..models import Item, SourceUnavailable


def collect(cfg: dict) -> list[Item]:
    """Instagram/Facebook trends. Needs a Meta API key and Meta App Review approval, not just a key."""
    raise SourceUnavailable("Instagram needs a Meta API key and Meta App Review approval - not yet connected")
