from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
import requests
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat

from reviewradar_github.app_jwt import create_app_jwt
from reviewradar_github.client import GitHubClient
from reviewradar_github.config import GitHubConfig, GitHubConfigurationError
from reviewradar_github.errors import GitHubAPIError
from reviewradar_github.models import PullRequestDetail
from reviewradar_github.service import GitHubService
from reviewradar_github.token_manager import InstallationTokenManager


class FakeResponse:
    def __init__(self, status_code: int = 200, payload=None, headers=None, text: str = "") -> None:
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}
        self.text = text
        self.closed = False

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload

    def iter_content(self, chunk_size=8192):
        if self.text:
            yield self.text.encode("utf-8")

    def close(self):
        self.closed = True


class FakeSession:
    def __init__(self, responses: list[FakeResponse]) -> None:
        self.responses = responses
        self.calls: list[dict] = []

    def request(self, method, url, **kwargs):
        self.calls.append({"method": method, "url": url, "kwargs": kwargs})
        return self.responses.pop(0)

    def post(self, url, **kwargs):
        self.calls.append({"method": "POST", "url": url, "kwargs": kwargs})
        return self.responses.pop(0)


def config_with_key(tmp_path: Path) -> tuple[GitHubConfig, object]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    key_path = tmp_path / "app.pem"
    key_path.write_bytes(private_key.private_bytes(Encoding.PEM, PrivateFormat.TraditionalOpenSSL, NoEncryption()))
    return GitHubConfig(123, "reviewradar", key_path, 456), private_key


def test_app_jwt_is_rs256_and_short_lived(tmp_path: Path) -> None:
    config, private_key = config_with_key(tmp_path)
    token = create_app_jwt(config, now=1_700_000_000)
    claims = jwt.decode(token, private_key.public_key(), algorithms=["RS256"], options={"verify_aud": False, "verify_exp": False})
    assert claims == {"iat": 1_699_999_940, "exp": 1_700_000_480, "iss": "123"}


def test_missing_key_is_reported_without_secret_content() -> None:
    config = GitHubConfig(123, "reviewradar", Path("missing.pem"), None)
    with pytest.raises(GitHubConfigurationError, match="private key file"):
        config.require_app_credentials()


def test_installation_token_is_cached_and_refreshed(tmp_path: Path) -> None:
    config, _ = config_with_key(tmp_path)
    now = [datetime(2026, 1, 1, tzinfo=timezone.utc)]
    session = FakeSession([
        FakeResponse(payload={"token": "token-one", "expires_at": "2026-01-01T01:00:00Z"}),
        FakeResponse(payload={"token": "token-two", "expires_at": "2026-01-01T02:00:00Z"}),
    ])
    manager = InstallationTokenManager(config, session=session, clock=lambda: now[0])
    assert manager.get(456) == "token-one"
    assert manager.get(456) == "token-one"
    now[0] = datetime(2026, 1, 1, 0, 59, 1, tzinfo=timezone.utc)
    assert manager.get(456) == "token-two"
    assert len(session.calls) == 2


def test_repository_pagination_and_pr_normalization() -> None:
    config = GitHubConfig(None, None, None, None, api_base_url="https://api.github.test", trusted_api_hosts=("api.github.test",))
    session = FakeSession([
        FakeResponse(payload={"repositories": [{"id": 1, "name": "one", "full_name": "org/one", "owner": {"login": "org"}, "private": True, "default_branch": "main", "html_url": "https://github.test/org/one"}]}, headers={"Link": '<https://api.github.test/installation/repositories?page=2>; rel="next"'}),
        FakeResponse(payload={"repositories": [{"id": 2, "name": "two", "full_name": "org/two", "owner": {"login": "org"}, "private": False, "default_branch": "trunk", "html_url": "https://github.test/org/two"}]}),
        FakeResponse(payload=[{"number": 7, "title": "Improve auth", "user": {"login": "maya"}, "state": "open", "draft": False, "base": {"ref": "main", "sha": "base"}, "head": {"ref": "feature", "sha": "head"}, "repository": {"full_name": "org/one"}, "html_url": "https://github.test/org/one/pull/7"}]),
    ])
    client = GitHubClient(config, session=session)
    client.tokens.get = lambda installation_id: "server-token"  # type: ignore[method-assign]
    repositories = client.list_repositories(456)
    pull_requests = client.list_open_pull_requests(456, "org", "one")
    assert [repo.full_name for repo in repositories] == ["org/one", "org/two"]
    assert pull_requests[0].head_sha == "head"
    assert session.calls[1]["kwargs"]["params"] == {}


def test_api_errors_remain_categorized_and_do_not_expose_tokens() -> None:
    config = GitHubConfig(None, None, None, None)
    session = FakeSession([FakeResponse(status_code=403, headers={"X-RateLimit-Remaining": "0"}, payload={"message": "secret-token-value"})])
    client = GitHubClient(config, session=session)
    client.tokens.get = lambda installation_id: "secret-token-value"  # type: ignore[method-assign]
    with pytest.raises(GitHubAPIError) as error:
        client.list_open_pull_requests(456, "org", "repo")
    assert error.value.kind == "rate_limit"
    assert "secret-token-value" not in str(error.value)


@pytest.mark.parametrize(
    ("status", "kind"),
    [(401, "authentication"), (403, "permission"), (404, "not_found"), (422, "invalid_request"), (429, "rate_limit"), (500, "server")],
)
def test_common_http_failures_are_categorized(status: int, kind: str) -> None:
    config = GitHubConfig(None, None, None, None)
    session = FakeSession([FakeResponse(status_code=status, payload={})] * 3)
    client = GitHubClient(config, session=session, max_retries=2)
    client.tokens.get = lambda installation_id: "server-token"  # type: ignore[method-assign]
    with pytest.raises(GitHubAPIError) as error:
        client.list_open_pull_requests(456, "org", "repo")
    assert error.value.kind == kind


def test_transient_server_error_is_retried() -> None:
    config = GitHubConfig(None, None, None, None)
    session = FakeSession([FakeResponse(status_code=503, payload={}), FakeResponse(payload=[])])
    client = GitHubClient(config, session=session, max_retries=1)
    client.tokens.get = lambda installation_id: "server-token"  # type: ignore[method-assign]
    assert client.list_open_pull_requests(456, "org", "repo") == ()
    assert len(session.calls) == 2


def test_network_timeout_is_reported_without_retrying_forever() -> None:
    class TimeoutSession(FakeSession):
        def request(self, method, url, **kwargs):
            self.calls.append({"method": method, "url": url, "kwargs": kwargs})
            raise requests.Timeout("connection timed out")

    client = GitHubClient(GitHubConfig(None, None, None, None), session=TimeoutSession([]), max_retries=1)
    client.tokens.get = lambda installation_id: "server-token"  # type: ignore[method-assign]
    with pytest.raises(GitHubAPIError, match="request failed"):
        client.list_open_pull_requests(456, "org", "repo")


def test_pull_request_detail_reports_missing_patch_and_truncated_diff() -> None:
    config = GitHubConfig(None, None, None, None, api_base_url="https://api.github.test", trusted_api_hosts=("api.github.test",))
    session = FakeSession([
        FakeResponse(payload={"number": 7, "title": "Improve auth", "user": {"login": "maya"}, "state": "open", "draft": False, "base": {"ref": "main", "sha": "base"}, "head": {"ref": "feature", "sha": "head"}, "repository": {"full_name": "org/one"}}),
        FakeResponse(payload=[{"filename": "binary.bin", "status": "added", "additions": 1, "deletions": 0, "changes": 1}]),
        FakeResponse(text="diff line\n" * 20),
    ])
    client = GitHubClient(config, session=session)
    client.tokens.get = lambda installation_id: "server-token"  # type: ignore[method-assign]
    detail = client.get_pull_request_detail(456, "org", "one", 7, max_diff_chars=20)
    assert isinstance(detail, PullRequestDetail)
    assert detail.files[0].patch is None
    assert detail.diff.truncated is True
    assert detail.pull_request.head_sha == "head"


def test_service_validates_installation_before_listing() -> None:
    class FakeClient:
        class Tokens:
            def get(self, installation_id):
                return "server-token"

        tokens = Tokens()

        def validate_installation(self, installation_id):
            from reviewradar_github.models import Installation

            return Installation(installation_id, 123, "reviewradar", "selected", "org")

    service = GitHubService(GitHubConfig(123, "reviewradar", None, None), client=FakeClient())
    installation = service.connect(456)
    assert installation.account == "org"
    assert service.installation_id == 456
