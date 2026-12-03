"""In-memory installation-token lifecycle management."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from threading import Lock
from typing import Any, Callable

import requests

from .app_jwt import create_app_jwt
from .config import GitHubConfig
from .errors import GitHubAPIError


class InstallationTokenManager:
    def __init__(self, config: GitHubConfig, session: requests.Session | None = None, clock: Callable[[], datetime] | None = None) -> None:
        self.config = config
        self.session = session or requests.Session()
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self._tokens: dict[int, tuple[str, datetime]] = {}
        self._locks: dict[int, Lock] = {}
        self._locks_guard = Lock()

    def get(self, installation_id: int) -> str:
        with self._lock_for(installation_id):
            cached = self._tokens.get(installation_id)
            if cached and cached[1] > self.clock() + timedelta(seconds=60):
                return cached[0]
            token, expires_at = self._request_token(installation_id)
            self._tokens[installation_id] = (token, expires_at)
            return token

    def invalidate(self, installation_id: int) -> None:
        with self._lock_for(installation_id):
            self._tokens.pop(installation_id, None)

    def invalidate_if_matches(self, installation_id: int, token: str | None) -> bool:
        with self._lock_for(installation_id):
            cached = self._tokens.get(installation_id)
            if cached and cached[0] == token:
                self._tokens.pop(installation_id, None)
                return True
            return False

    def _lock_for(self, installation_id: int) -> Lock:
        with self._locks_guard:
            return self._locks.setdefault(installation_id, Lock())

    def _request_token(self, installation_id: int) -> tuple[str, datetime]:
        self.config.require_app_credentials()
        url = f"{self.config.api_base_url}/app/installations/{installation_id}/access_tokens"
        try:
            response = self.session.post(url, headers={"Authorization": f"Bearer {create_app_jwt(self.config)}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": self.config.api_version, "User-Agent": "ReviewRadar/2.0"}, timeout=10, allow_redirects=False)
        except requests.RequestException as exc:
            raise GitHubAPIError("network", "GitHub token request failed") from exc
        if 300 <= response.status_code < 400:
            self._close_response(response)
            raise GitHubAPIError("api", "GitHub returned an unexpected redirect while issuing an installation token")
        if response.status_code >= 400:
            self._close_response(response)
            raise GitHubAPIError.from_response(response, "installation token request failed")
        try:
            payload: dict[str, Any] = response.json()
            token = str(payload["token"])
            expires_at = datetime.fromisoformat(str(payload["expires_at"]).replace("Z", "+00:00"))
        except (ValueError, KeyError, TypeError) as exc:
            self._close_response(response)
            raise GitHubAPIError("malformed", "GitHub returned a malformed installation token response") from exc
        self._close_response(response)
        if not token or expires_at.tzinfo is None:
            raise GitHubAPIError("malformed", "GitHub returned an invalid installation token response")
        return token, expires_at

    @staticmethod
    def _close_response(response: Any) -> None:
        close = getattr(response, "close", None)
        if callable(close):
            close()
