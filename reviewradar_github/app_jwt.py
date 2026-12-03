"""Short-lived RS256 JWTs used to authenticate as a GitHub App."""

from __future__ import annotations

import time

import jwt

from .config import GitHubConfig


def create_app_jwt(config: GitHubConfig, now: int | None = None) -> str:
    config.require_app_credentials()
    issued_at = int(time.time() if now is None else now) - 60
    payload = {"iat": issued_at, "exp": issued_at + 540, "iss": str(config.app_id)}
    private_key = config.private_key_path.read_bytes()
    return str(jwt.encode(payload, private_key, algorithm="RS256", headers={"typ": "JWT"}))
