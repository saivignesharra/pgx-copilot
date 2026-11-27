"""Minimal client for any OpenAI-compatible chat API (Ollama by default).

Config via env:
  PGX_LLM_URL    default http://localhost:11434/v1   (Ollama)
  PGX_LLM_MODEL  default qwen2.5:7b
  PGX_LLM_KEY    API key, if the provider needs one
"""
import json
import os
import re

import httpx


class LLM:
    def __init__(self, url=None, model=None, key=None, timeout=180):
        self.url = (url or os.getenv("PGX_LLM_URL", "http://localhost:11434/v1")).rstrip("/")
        self.model = model or os.getenv("PGX_LLM_MODEL", "qwen2.5:7b")
        self.key = key or os.getenv("PGX_LLM_KEY", "")
        self.timeout = timeout

    def _headers(self):
        return {"Authorization": f"Bearer {self.key}"} if self.key else {}

    def available(self):
        try:
            return httpx.get(f"{self.url}/models", headers=self._headers(), timeout=3).is_success
        except httpx.HTTPError:
            return False

    def chat(self, messages, tools=None):
        body = {"model": self.model, "messages": messages, "temperature": 0}
        if tools:
            body["tools"] = tools
        r = httpx.post(f"{self.url}/chat/completions", json=body,
                       headers=self._headers(), timeout=self.timeout)
        r.raise_for_status()
        msg = r.json()["choices"][0]["message"]
        msg["content"] = re.sub(r"<think>.*?</think>", "", msg.get("content") or "", flags=re.S).strip()
        for call in msg.get("tool_calls") or []:
            args = call["function"].get("arguments") or {}
            call["function"]["arguments"] = json.loads(args) if isinstance(args, str) else args
        return msg
