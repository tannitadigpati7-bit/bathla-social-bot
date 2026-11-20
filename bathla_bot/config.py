from __future__ import annotations

import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def load_config(path: str | Path | None = None) -> dict:
    p = Path(path) if path else ROOT / "config.yaml"
    with open(p, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    pillars = cfg.get("pillars", {})
    if pillars and sum(pillars.values()) != 100:
        raise ValueError("pillars in config.yaml must add up to 100, got %s" % sum(pillars.values()))
    return cfg


def env(name: str, default: str | None = None, required: bool = False) -> str | None:
    val = os.environ.get(name, default)
    if required and not val:
        raise RuntimeError("Missing required environment variable: %s" % name)
    return val or None


def load_dotenv_if_present() -> None:
    """Tiny .env loader for local runs. GitHub Actions uses real secrets instead."""
    p = ROOT / ".env"
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())
