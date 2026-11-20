from __future__ import annotations

import json
import re
from typing import Any

from .config import env

DEFAULT_WEB_SEARCH_TOOL = "web_search_20250305"  # override with the WEB_SEARCH_TOOL env var if Anthropic retires it


def g(obj: Any, key: str, default: Any = None) -> Any:
    """Read a field from an SDK object or a plain dict."""
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def parse_json(text: str) -> Any:
    """Pull the first JSON object or array out of a model reply, tolerating code fences and chatter."""
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.M).strip()
    for opener, closer in (("[", "]"), ("{", "}")):
        start = text.find(opener)
        end = text.rfind(closer)
        if start != -1 and end > start:
            try:
                return json.loads(text[start:end + 1])
            except json.JSONDecodeError:
                continue
    raise ValueError("No valid JSON found in model reply")


class LLM:
    def __init__(self, client: Any = None):
        if client is None:
            import anthropic

            client = anthropic.Anthropic(api_key=env("ANTHROPIC_API_KEY", required=True))
        self.client = client
        self.fast = env("CLAUDE_MODEL_FAST", "claude-haiku-5-5")
        self.smart = env("CLAUDE_MODEL_SMART", "claude-sonnet-5-5")
        self.usage = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "web_searches": 0}

    def _track(self, resp: Any) -> None:
        self.usage["calls"] += 1
        u = g(resp, "usage")
        if u:
            self.usage["input_tokens"] += g(u, "input_tokens", 0) or 0
            self.usage["output_tokens"] += g(u, "output_tokens", 0) or 0
            stu = g(u, "server_tool_use")
            if stu:
                self.usage["web_searches"] += g(stu, "web_search_requests", 0) or 0

    @staticmethod
    def _text(resp: Any) -> str:
        return "".join(g(b, "text", "") or "" for b in g(resp, "content", []) if g(b, "type") == "text")

    def json_call(self, system: str, user: str, model: str | None = None, max_tokens: int = 4000) -> Any:
        resp = self.client.messages.create(
            model=model or self.fast, max_tokens=max_tokens, system=system,
            messages=[{"role": "user", "content": user}])
        self._track(resp)
        return parse_json(self._text(resp))

    def search_call(self, system: str, user: str, max_uses: int, model: str | None = None,
                    max_tokens: int = 4000) -> tuple[str, set[str]]:
        """Run a request with Claude's web search tool. Returns (text, set of URLs the search really returned)."""
        tools = [{"type": env("WEB_SEARCH_TOOL", DEFAULT_WEB_SEARCH_TOOL), "name": "web_search", "max_uses": max_uses}]
        messages: list[dict] = [{"role": "user", "content": user}]
        urls: set[str] = set()
        text = ""
        for _ in range(4):  # long searches can pause; continue a few times at most
            resp = self.client.messages.create(model=model or self.smart, max_tokens=max_tokens,
                                               system=system, tools=tools, messages=messages)
            self._track(resp)
            for block in g(resp, "content", []):
                if g(block, "type") == "web_search_tool_result":
                    content = g(block, "content", [])
                    if isinstance(content, list):
                        for r in content:
                            u = g(r, "url")
                            if u:
                                urls.add(u)
            text = self._text(resp) or text
            if g(resp, "stop_reason") != "pause_turn":
                break
            dump = [b.model_dump() if hasattr(b, "model_dump") else b for b in g(resp, "content", [])]
            messages.append({"role": "assistant", "content": dump})
        return text, urls
