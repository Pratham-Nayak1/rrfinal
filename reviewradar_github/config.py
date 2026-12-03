"""Non-secret GitHub App configuration loaded from the process environment."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit, urlunsplit


API_VERSION = "2022-11-28"
DEFAULT_API_BASE_URL = "https://api.github.com"
TRUSTED_API_HOSTS_ENV = "GITHUB_TRUSTED_API_HOSTS"
MAX_API_PATH_LENGTH = 4096


class GitHubConfigurationError(ValueError):
    """Raised when local GitHub App configuration is incomplete or invalid."""


@dataclass(frozen=True)
class GitHubConfig:
    app_id: int | None
    app_slug: str | None
    private_key_path: Path | None
    installation_id: int | None
    api_base_url: str = DEFAULT_API_BASE_URL
    api_version: str = API_VERSION
    trusted_api_hosts: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "api_base_url", self.validate_api_base_url(self.api_base_url, self.trusted_api_hosts))

    @staticmethod
    def validate_api_base_url(value: str, trusted_api_hosts: tuple[str, ...] = ()) -> str:
        return GitHubConfig.validate_api_url(value, trusted_api_hosts)

    @staticmethod
    def validate_api_url(value: str, trusted_api_hosts: tuple[str, ...] = (), *, allow_query: bool = False) -> str:
        raw = str(value or "").strip().rstrip("/")
        try:
            parsed = urlsplit(raw)
            port = parsed.port
        except ValueError as exc:
            raise GitHubConfigurationError("GITHUB_API_BASE_URL is malformed") from exc
        if parsed.scheme.lower() != "https" or not parsed.hostname:
            raise GitHubConfigurationError("GITHUB_API_BASE_URL must be an HTTPS URL")
        if parsed.username or parsed.password or (parsed.query and not allow_query) or parsed.fragment:
            raise GitHubConfigurationError("GITHUB_API_BASE_URL must not contain credentials, a query, or a fragment")
        if port not in (None, 443):
            raise GitHubConfigurationError("GITHUB_API_BASE_URL must use the default HTTPS port")
        if len(parsed.path) > MAX_API_PATH_LENGTH:
            raise GitHubConfigurationError("GITHUB_API_BASE_URL path is too long")
        decoded_path = parsed.path
        while True:
            if "\\" in decoded_path:
                raise GitHubConfigurationError("GITHUB_API_BASE_URL must not contain backslashes")
            if re.search(r"%(?![0-9a-fA-F]{2})", decoded_path):
                raise GitHubConfigurationError("GITHUB_API_BASE_URL contains malformed percent-encoding")
            next_path = unquote(decoded_path)
            if next_path == decoded_path:
                break
            decoded_path = next_path
        path_segments = decoded_path.split("/")
        if any(segment in {".", ".."} for segment in path_segments):
            raise GitHubConfigurationError("GITHUB_API_BASE_URL must not contain dot path segments")
        canonical_path = "/" + "/".join(segment for segment in path_segments if segment)
        host = parsed.hostname.rstrip(".").lower()
        allowed = {"api.github.com", *(item.strip().lower().rstrip(".") for item in trusted_api_hosts if item.strip())}
        if host not in allowed:
            raise GitHubConfigurationError("GITHUB_API_BASE_URL host is not trusted")
        return urlunsplit((parsed.scheme.lower(), parsed.netloc, canonical_path if canonical_path != "/" else "", parsed.query if allow_query else "", ""))

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> "GitHubConfig":
        values = os.environ if environ is None else environ
        raw_app_id = values.get("GITHUB_APP_ID", "").strip()
        raw_installation_id = values.get("GITHUB_APP_INSTALLATION_ID", "").strip()
        try:
            app_id = int(raw_app_id) if raw_app_id else None
        except ValueError as exc:
            raise GitHubConfigurationError("GITHUB_APP_ID must be an integer") from exc
        try:
            installation_id = int(raw_installation_id) if raw_installation_id else None
        except ValueError as exc:
            raise GitHubConfigurationError("GITHUB_APP_INSTALLATION_ID must be an integer") from exc

        key_value = values.get("GITHUB_APP_PRIVATE_KEY_PATH", "").strip()
        trusted_hosts = tuple(item.strip() for item in values.get(TRUSTED_API_HOSTS_ENV, "").split(",") if item.strip())
        return cls(
            app_id=app_id,
            app_slug=values.get("GITHUB_APP_SLUG", "").strip() or None,
            private_key_path=Path(key_value).expanduser() if key_value else None,
            installation_id=installation_id,
            api_base_url=(values.get("GITHUB_API_BASE_URL", DEFAULT_API_BASE_URL).strip().rstrip("/") or DEFAULT_API_BASE_URL),
            trusted_api_hosts=trusted_hosts,
        )

    @property
    def identity(self) -> tuple[object, ...]:
        return (self.app_id, self.app_slug, str(self.private_key_path), self.installation_id, self.api_base_url)

    @property
    def app_configured(self) -> bool:
        return bool(self.app_id and self.app_slug and self.private_key_path and self.private_key_path.is_file())

    def missing(self) -> list[str]:
        missing: list[str] = []
        if not self.app_id:
            missing.append("GITHUB_APP_ID")
        if not self.app_slug:
            missing.append("GITHUB_APP_SLUG")
        if not self.private_key_path:
            missing.append("GITHUB_APP_PRIVATE_KEY_PATH")
        elif not self.private_key_path.is_file():
            missing.append("private key file (GITHUB_APP_PRIVATE_KEY_PATH)")
        return missing

    def installation_url(self) -> str | None:
        if not self.app_slug:
            return None
        return f"https://github.com/apps/{quote(self.app_slug, safe='')}/installations/new"

    def require_app_credentials(self) -> None:
        missing = self.missing()
        if missing:
            raise GitHubConfigurationError("GitHub App configuration is incomplete: " + ", ".join(missing))

    def require_installation(self, installation_id: int | None = None) -> int:
        resolved = installation_id or self.installation_id
        if not resolved:
            raise GitHubConfigurationError("No GitHub installation ID is configured or available from the installation redirect")
        return resolved
