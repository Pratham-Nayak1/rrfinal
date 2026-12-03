"""Injected provider boundary and the optional OpenRouter transport."""

from __future__ import annotations

from collections.abc import Callable
import json
import os
import time
from typing import Any, Protocol

import requests

from .contracts import ReviewRequest


class ProviderError(Exception):
    """Safe provider failure without response or credential contents."""


class ProviderTimeout(ProviderError):
    """Deterministic timeout state for provider tests."""


class ProviderRateLimited(ProviderError):
    """The provider rejected the request because of rate limits."""


class ReviewProvider(Protocol):
    def complete(self, request: ReviewRequest) -> str | dict[str, Any]: ...


class OpenRouterProvider:
    """Small, secret-free HTTP adapter for OpenRouter's chat-completions API."""

    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        timeout: float = 45.0,
        max_response_chars: int = 100_000,
        retries: int = 1,
        session: requests.Session | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        if not api_key.strip() or not model.strip():
            raise ValueError("OpenRouter API key and model are required")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.max_response_chars = max_response_chars
        self.retries = max(0, retries)
        self.session = session or requests.Session()
        self.sleep = sleep or time.sleep

    @classmethod
    def from_env(cls) -> "OpenRouterProvider":
        api_key = os.getenv("OPENROUTER_API_KEY")
        if not api_key:
            raise ProviderError("OPENROUTER_API_KEY is not configured")
        return cls(api_key, os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini"))

    def complete(self, request: ReviewRequest) -> dict[str, Any]:
        payload = {
            "model": self.model,
            "temperature": 0,
            "max_tokens": 8_000,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": request.system_instruction},
                {"role": "user", "content": json.dumps(_request_payload(request), ensure_ascii=False)},
            ],
        }
        for attempt in range(self.retries + 1):
            try:
                response = self.session.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                    json=payload,
                    timeout=self.timeout,
                )
            except requests.Timeout as exc:
                if attempt < self.retries:
                    self.sleep(0.5 * (attempt + 1))
                    continue
                raise ProviderTimeout("OpenRouter request timed out") from exc
            except requests.RequestException as exc:
                raise ProviderError("OpenRouter request failed") from exc
            if response.status_code == 429:
                if attempt < self.retries:
                    self.sleep(0.5 * (attempt + 1))
                    continue
                raise ProviderRateLimited("OpenRouter rate limit reached")
            if response.status_code >= 500 and attempt < self.retries:
                self.sleep(0.5 * (attempt + 1))
                continue
            if response.status_code >= 400:
                raise ProviderError("OpenRouter rejected the request")
            if len(response.text) > self.max_response_chars:
                raise ProviderError("OpenRouter response exceeded the configured limit")
            try:
                content = response.json()["choices"][0]["message"]["content"]
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                raise ProviderError("OpenRouter returned a malformed response") from exc
            if not isinstance(content, str) or len(content) > self.max_response_chars:
                raise ProviderError("OpenRouter returned an invalid response body")
            return json.loads(content)
        raise ProviderError("OpenRouter request failed")


def _request_payload(request: ReviewRequest) -> dict[str, Any]:
    return {
        "reviewer": request.reviewer.value,
        "snapshot_id": request.snapshot.identity.snapshot_id,
        "repository": f"{request.snapshot.identity.repository_owner}/{request.snapshot.identity.repository_name}",
        "pull_request": request.snapshot.identity.pull_request_number,
        "head_sha": request.snapshot.identity.requested_head_sha,
        "context": [
            {"kind": item.kind, "path": item.path, "content": item.content, "start_line": item.start_line, "end_line": item.end_line}
            for item in request.context.items
        ],
        "static_evidence": list(request.context.static_evidence),
    }


class FakeProvider:
    """Test-only provider. It never accesses a network or filesystem."""

    def __init__(self, response: str | dict[str, Any] | Exception | Callable[[ReviewRequest], str | dict[str, Any]]):
        self.response = response
        self.calls: list[ReviewRequest] = []

    def complete(self, request: ReviewRequest) -> str | dict[str, Any]:
        self.calls.append(request)
        if isinstance(self.response, Exception):
            raise self.response
        if callable(self.response):
            return self.response(request)
        return self.response
