"""Safe, categorized errors from the GitHub boundary."""

from __future__ import annotations

from typing import Any


class GitHubAPIError(RuntimeError):
    def __init__(self, kind: str, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.kind = kind
        self.status_code = status_code

    @classmethod
    def from_response(cls, response: Any, context: str) -> "GitHubAPIError":
        status = int(getattr(response, "status_code", 0) or 0)
        headers = getattr(response, "headers", {}) or {}
        if status == 401:
            kind, message = "authentication", "GitHub authentication was rejected"
        elif status == 403 and (str(headers.get("X-RateLimit-Remaining", "")) == "0" or "Retry-After" in headers):
            kind, message = "rate_limit", "GitHub rate limit reached"
        elif status in (403, 404):
            kind, message = ("permission", "GitHub denied access to this resource") if status == 403 else ("not_found", "GitHub resource was not found or is inaccessible")
        elif status == 422:
            kind, message = "invalid_request", "GitHub rejected the request"
        elif status == 429:
            kind, message = "rate_limit", "GitHub rate limit reached"
        elif status >= 500:
            kind, message = "server", "GitHub returned a server error"
        else:
            kind, message = "api", "GitHub returned an unexpected API error"
        return cls(kind, f"{context}: {message}", status)
