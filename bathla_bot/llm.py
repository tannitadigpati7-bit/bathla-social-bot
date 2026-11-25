from __future__ import annotations

import json
import re
import time
from typing import Any

from .config import env

RETRY_STATUS = {429, 500, 503}  # Gemini free tier: transient overload/rate-limit, worth one retry


def _with_retry(call, attempts: int = 5) -> Any:
    for i in range(attempts):
        try:
            return call()
        except Exception as e:
            code = getattr(e, "code", None) or getattr(e, "status_code", None)
            if code not in RETRY_STATUS or i == attempts - 1:
                raise
            time.sleep(min(2 ** i, 20))  # 1s, 2s, 4s, 8s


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
    """Gemini-backed. Free tier (no billing) via Google AI Studio keys."""

    def __init__(self, client: Any = None):
        if client is None:
            from google import genai

            client = genai.Client(api_key=env("GEMINI_API_KEY", required=True))
        self.client = client
        self.fast = env("GEMINI_MODEL_FAST", "gemini-3.8-flash")
        self.smart = env("GEMINI_MODEL_SMART", "gemini-3.8-flash")
        self.usage = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "web_searches": 0}

    def _track(self, resp: Any, searched: bool = False) -> None:
        self.usage["calls"] += 1
        u = getattr(resp, "usage_metadata", None)
        if u:
            self.usage["input_tokens"] += getattr(u, "prompt_token_count", 0) or 0
            self.usage["output_tokens"] += getattr(u, "candidates_token_count", 0) or 0
        if searched:
            self.usage["web_searches"] += 1

    def json_call(self, system: str, user: str, model: str | None = None, max_tokens: int = 4000) -> Any:
        from google.genai import types

        resp = _with_retry(lambda: self.client.models.generate_content(
            model=model or self.fast, contents=user,
            config=types.GenerateContentConfig(system_instruction=system, max_output_tokens=max_tokens)))
        self._track(resp)
        return parse_json(resp.text or "")

    def search_call(self, system: str, user: str, max_uses: int, model: str | None = None,
                    max_tokens: int = 4000) -> tuple[str, set[str]]:
        """Run a request with Gemini's Google Search grounding tool. Returns (text, set of URLs it really returned)."""
        from google.genai import types

        resp = _with_retry(lambda: self.client.models.generate_content(
            model=model or self.smart, contents=user,
            config=types.GenerateContentConfig(
                system_instruction=system, max_output_tokens=max_tokens,
                tools=[types.Tool(google_search=types.GoogleSearch())])))
        self._track(resp, searched=True)
        urls: set[str] = set()
        meta = getattr(resp.candidates[0], "grounding_metadata", None) if resp.candidates else None
        for chunk in getattr(meta, "grounding_chunks", None) or []:
            web = getattr(chunk, "web", None)
            if web and getattr(web, "uri", None):
                urls.add(web.uri)
        return resp.text or "", urls
