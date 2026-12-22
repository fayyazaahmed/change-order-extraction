"""Thin OpenAI-compatible client. Configure with LLM_API_KEY / LLM_BASE_URL / LLM_MODEL."""
from __future__ import annotations

import os
from typing import Protocol


class LLMError(RuntimeError):
    pass


class LLMClient(Protocol):
    def complete(self, system: str, user: str, temperature: float = 0.0) -> str: ...


class OpenAICompatClient:
    def __init__(self, api_key: str | None = None, base_url: str | None = None,
                 model: str | None = None) -> None:
        from openai import OpenAI

        api_key = api_key or os.environ.get("LLM_API_KEY")
        if not api_key:
            raise LLMError("LLM_API_KEY is not set")
        self.model = model or os.environ.get("LLM_MODEL", "gpt-4o-mini")
        self._client = OpenAI(
            api_key=api_key,
            base_url=base_url or os.environ.get("LLM_BASE_URL") or None,
            timeout=90,
            max_retries=3,
        )

    def complete(self, system: str, user: str, temperature: float = 0.0) -> str:
        import openai

        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        try:
            r = self._client.chat.completions.create(
                model=self.model, messages=messages, temperature=temperature,
                response_format={"type": "json_object"},
            )
        except openai.BadRequestError:
            # Some providers/models reject response_format or temperature: retry plain.
            r = self._client.chat.completions.create(model=self.model, messages=messages)
        return r.choices[0].message.content or ""
