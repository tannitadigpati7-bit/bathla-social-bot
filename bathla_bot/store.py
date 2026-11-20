from __future__ import annotations

import json
import sqlite3
from typing import Any

from .config import env

ITEM_COLS = ["id", "run_date", "source", "title", "url", "summary", "metrics",
             "relevance", "pillar", "action", "reason"]


class SQLiteStore:
    """Local store for testing. GitHub Actions runners are wiped after every run, so use Supabase there."""

    def __init__(self, path: str = "bot.db"):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(
            """
            create table if not exists items (
              id text primary key, run_date text, source text, title text, url text, summary text,
              metrics text, relevance int, pillar text, action text, reason text);
            create table if not exists kv (key text primary key, value text);
            create table if not exists plans (month text primary key, plan text);
            """
        )

    def upsert_items(self, items: list[dict]) -> None:
        for it in items:
            row = dict(it)
            row["metrics"] = json.dumps(row.get("metrics") or {})
            cols = ",".join(ITEM_COLS)
            marks = ",".join("?" for _ in ITEM_COLS)
            self.db.execute("insert or replace into items (%s) values (%s)" % (cols, marks),
                            [row.get(c) for c in ITEM_COLS])
        self.db.commit()

    def existing_scores(self, ids: list[str]) -> dict[str, int | None]:
        out: dict[str, int | None] = {}
        for i in range(0, len(ids), 200):
            chunk = ids[i:i + 200]
            q = "select id, relevance from items where id in (%s)" % ",".join("?" for _ in chunk)
            for r in self.db.execute(q, chunk):
                out[r["id"]] = r["relevance"]
        return out

    def items_since(self, date_str: str, min_relevance: int = 0, limit: int = 500) -> list[dict]:
        q = ("select * from items where run_date >= ? and coalesce(relevance, -1) >= ? "
             "order by relevance desc limit ?")
        rows = [dict(r) for r in self.db.execute(q, (date_str, min_relevance, limit))]
        for r in rows:
            r["metrics"] = json.loads(r["metrics"] or "{}")
        return rows

    def get_kv(self, key: str) -> Any | None:
        r = self.db.execute("select value from kv where key=?", (key,)).fetchone()
        return json.loads(r["value"]) if r else None

    def set_kv(self, key: str, value: Any) -> None:
        self.db.execute("insert or replace into kv (key, value) values (?, ?)", (key, json.dumps(value)))
        self.db.commit()

    def save_plan(self, month: str, plan: dict) -> None:
        self.db.execute("insert or replace into plans (month, plan) values (?, ?)", (month, json.dumps(plan)))
        self.db.commit()

    def get_plan(self, month: str) -> dict | None:
        r = self.db.execute("select plan from plans where month=?", (month,)).fetchone()
        return json.loads(r["plan"]) if r else None


class SupabaseStore:
    """Supabase over its REST API (PostgREST). Run supabase_schema.sql once to create the tables."""

    def __init__(self, url: str, key: str):
        import requests

        self.http = requests.Session()
        self.base = url.rstrip("/") + "/rest/v1"
        self.http.headers.update({"apikey": key, "Authorization": "Bearer " + key,
                                  "Content-Type": "application/json"})

    def _req(self, method: str, path: str, **kw):
        r = self.http.request(method, self.base + path, timeout=30, **kw)
        if r.status_code >= 300:
            raise RuntimeError("Supabase %s %s failed: %s %s" % (method, path, r.status_code, r.text[:300]))
        return r

    def upsert_items(self, items: list[dict]) -> None:
        for i in range(0, len(items), 100):
            chunk = [{c: it.get(c) for c in ITEM_COLS} for it in items[i:i + 100]]
            self._req("POST", "/items?on_conflict=id", json=chunk,
                      headers={"Prefer": "resolution=merge-duplicates,return=minimal"})

    def existing_scores(self, ids: list[str]) -> dict[str, int | None]:
        out: dict[str, int | None] = {}
        for i in range(0, len(ids), 50):
            chunk = ids[i:i + 50]
            r = self._req("GET", "/items", params={"select": "id,relevance", "id": "in.(%s)" % ",".join(chunk)})
            for row in r.json():
                out[row["id"]] = row["relevance"]
        return out

    def items_since(self, date_str: str, min_relevance: int = 0, limit: int = 500) -> list[dict]:
        r = self._req("GET", "/items", params={
            "select": "*", "run_date": "gte." + date_str, "relevance": "gte.%d" % min_relevance,
            "order": "relevance.desc.nullslast", "limit": str(limit)})
        return r.json()

    def get_kv(self, key: str) -> Any | None:
        r = self._req("GET", "/kv", params={"select": "value", "key": "eq." + key})
        rows = r.json()
        return rows[0]["value"] if rows else None

    def set_kv(self, key: str, value: Any) -> None:
        self._req("POST", "/kv?on_conflict=key", json=[{"key": key, "value": value}],
                  headers={"Prefer": "resolution=merge-duplicates,return=minimal"})

    def save_plan(self, month: str, plan: dict) -> None:
        self._req("POST", "/plans?on_conflict=month", json=[{"month": month, "plan": plan}],
                  headers={"Prefer": "resolution=merge-duplicates,return=minimal"})

    def get_plan(self, month: str) -> dict | None:
        r = self._req("GET", "/plans", params={"select": "plan", "month": "eq." + month})
        rows = r.json()
        return rows[0]["plan"] if rows else None


def get_store():
    url, key = env("SUPABASE_URL"), env("SUPABASE_SERVICE_KEY")
    if url and key:
        return SupabaseStore(url, key)
    return SQLiteStore()
