from __future__ import annotations

from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat

from reviewradar_github.client import GitHubClient
from reviewradar_github.config import GitHubConfig, GitHubConfigurationError
from reviewradar_github.errors import GitHubAPIError
from reviewradar_github.service import GitHubService
from reviewradar_ui.components import pill, safe_github_url


class Response:
    def __init__(self, payload=None, status_code=200, headers=None):
        self._payload = payload
        self.status_code = status_code
        self.headers = headers or {}
        self.text = ""

    def json(self):
        return self._payload


class Session:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return self.responses.pop(0)

    def post(self, url, **kwargs):
        self.calls.append(("POST", url, kwargs))
        return self.responses.pop(0)


def app_config(tmp_path: Path, *, host: str = "api.github.test", slug: str = "reviewradar") -> GitHubConfig:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    path = tmp_path / "app.pem"
    path.write_bytes(key.private_bytes(Encoding.PEM, PrivateFormat.TraditionalOpenSSL, NoEncryption()))
    return GitHubConfig(123, slug, path, 456, f"https://{host}", trusted_api_hosts=(host,))


@pytest.mark.parametrize(
    "url",
    [
        "http://api.github.com",
        "https://untrusted.example",
        "https://user:password@api.github.com",
        "https://api.github.com?token=1",
        "https://api.github.com#fragment",
        "https://[malformed",
    ],
)
def test_api_base_url_rejects_unsafe_values(url: str) -> None:
    with pytest.raises(GitHubConfigurationError):
        GitHubConfig(None, None, None, None, api_base_url=url)


def test_api_base_url_accepts_github_and_explicit_enterprise_host() -> None:
    assert GitHubConfig(None, None, None, None).api_base_url == "https://api.github.com"
    config = GitHubConfig(None, None, None, None, "https://ghe.example/api/v3", trusted_api_hosts=("ghe.example",))
    assert config.api_base_url == "https://ghe.example/api/v3"


@pytest.mark.parametrize("url", ["https://ghe.example/api/./v3", "https://ghe.example/api/v3/../evil", "https://ghe.example/api/%2e%2e/evil", "https://ghe.example/api/%2E/v3", "https://ghe.example/api/%252e%252e/evil"])
def test_api_base_url_rejects_literal_and_encoded_dot_segments(url: str) -> None:
    with pytest.raises(GitHubConfigurationError):
        GitHubConfig(None, None, None, None, url, trusted_api_hosts=("ghe.example",))


@pytest.mark.parametrize(
    "url",
    [
        "https://ghe.example/api/\\secret",
        "https://ghe.example/api/%5c%2e%2e%5csecret",
        "https://ghe.example/api/%5C%2E%2E%5Csecret",
        "https://ghe.example/api/%255c%252e%252e%255csecret",
        "https://ghe.example/api/%25255c%2525252e%2525252e%25255csecret",
        "https://ghe.example/api/%2f%5c%2e%2e%5csecret",
    ],
)
def test_api_base_url_rejects_literal_encoded_and_nested_backslashes(url: str) -> None:
    with pytest.raises(GitHubConfigurationError):
        GitHubConfig(None, None, None, None, url, trusted_api_hosts=("ghe.example",))


@pytest.mark.parametrize("layers", range(1, 10))
def test_api_base_url_rejects_arbitrarily_deeply_encoded_dot_segments(layers: int) -> None:
    encoded_parent = ".."
    for _ in range(layers):
        encoded_parent = encoded_parent.replace("%", "%25").replace(".", "%2e")
    with pytest.raises(GitHubConfigurationError):
        GitHubConfig(None, None, None, None, f"https://ghe.example/api/{encoded_parent}/evil", trusted_api_hosts=("ghe.example",))


@pytest.mark.parametrize(
    "url",
    [
        "https://ghe.example/api/%2f%2e%2e%2fsecret",
        "https://ghe.example/api/%252f%252e%252e%252fsecret",
        "https://ghe.example/api/%",
        "https://ghe.example/api/%2",
        "https://ghe.example/api/%zz",
    ],
)
def test_api_base_url_rejects_encoded_separators_and_malformed_encoding(url: str) -> None:
    with pytest.raises(GitHubConfigurationError):
        GitHubConfig(None, None, None, None, url, trusted_api_hosts=("ghe.example",))


def test_deep_encoding_example_is_rejected_before_http() -> None:
    with pytest.raises(GitHubConfigurationError):
        GitHubConfig(
            None,
            None,
            None,
            None,
            "https://ghe.example/api/%252525252e%252525252e/evil",
            trusted_api_hosts=("ghe.example",),
        )


def test_excessively_nested_encoding_is_rejected_without_unbounded_decoding() -> None:
    encoded_parent = ".."
    for _ in range(2000):
        encoded_parent = encoded_parent.replace("%", "%25").replace(".", "%2e")
    with pytest.raises(GitHubConfigurationError):
        GitHubConfig(None, None, None, None, f"https://ghe.example/api/{encoded_parent}", trusted_api_hosts=("ghe.example",))


def test_encoded_traversal_pagination_is_rejected_before_follow_up_request() -> None:
    config = GitHubConfig(None, None, None, None, "https://ghe.example/api/v3", trusted_api_hosts=("ghe.example",))
    session = Session([Response(payload={"repositories": []}, headers={"Link": '<https://ghe.example/api/v3/%252525252e%252525252e/evil>; rel="next"'})])
    client = GitHubClient(config, session=session)
    client.tokens.get = lambda installation_id: "token"  # type: ignore[method-assign]
    with pytest.raises(GitHubAPIError, match="unsafe pagination"):
        client.list_repositories(456)
    assert len(session.calls) == 1


def enterprise_client() -> tuple[GitHubClient, Session]:
    config = GitHubConfig(None, None, None, None, "https://ghe.example/api/v3", trusted_api_hosts=("ghe.example",))
    session = Session([Response(payload=[])])
    client = GitHubClient(config, session=session)
    client.tokens.get = lambda installation_id: "token"  # type: ignore[method-assign]
    return client, session


def test_url_rejects_dot_segments_instead_of_escaping_enterprise_base_path() -> None:
    client, _ = enterprise_client()
    with pytest.raises(GitHubAPIError):
        client._url("/repos/../../evil/pulls")


@pytest.mark.parametrize("owner,repo", [("../..", "evil"), ("org/name", "repo"), ("org", "repo/name"), ("org\\name", "repo"), ("org", "repo\\name"), (".", "repo"), ("org", ".."), ("%252e%252e", "repo")])
def test_repository_components_are_rejected_before_http(owner: str, repo: str) -> None:
    client, session = enterprise_client()
    with pytest.raises(GitHubAPIError):
        client.list_open_pull_requests(456, owner, repo)
    assert session.calls == []


@pytest.mark.parametrize(
    "url",
    [
        "https://ghe.example/api/evil",
        "https://ghe.example/api/v30/repos/org/repo/pulls",
        "https://ghe.example/api/v3evil/repos/org/repo/pulls",
        "https://attacker.example/api/v3/repos/org/repo/pulls",
        "http://ghe.example/api/v3/repos/org/repo/pulls",
    ],
)
def test_final_request_validation_rejects_outside_base_path_or_untrusted_url(url: str) -> None:
    client, session = enterprise_client()
    with pytest.raises(GitHubAPIError, match="trusted"):
        client._send("GET", url, installation_id=456)
    assert session.calls == []


def test_final_request_validation_accepts_leading_and_relative_endpoint_paths() -> None:
    client, _ = enterprise_client()
    assert client._url("/repos/org/repo/pulls") == "https://ghe.example/api/v3/repos/org/repo/pulls"
    assert client._url("repos/org/repo/pulls") == "https://ghe.example/api/v3/repos/org/repo/pulls"


def test_api_base_url_canonicalizes_repeated_slashes_without_changing_scope() -> None:
    config = GitHubConfig(None, None, None, None, "https://ghe.example//api///v3/", trusted_api_hosts=("ghe.example",))
    assert config.api_base_url == "https://ghe.example/api/v3"


def test_redirect_is_not_followed_or_forwarded() -> None:
    session = Session([Response(status_code=302, headers={"Location": "https://attacker.example/steal"})])
    client = GitHubClient(GitHubConfig(None, None, None, None), session=session)
    client.tokens.get = lambda installation_id: "installation-token"  # type: ignore[method-assign]
    with pytest.raises(GitHubAPIError, match="redirect"):
        client.list_open_pull_requests(456, "org", "repo")
    assert len(session.calls) == 1
    assert session.calls[0][2]["allow_redirects"] is False


def test_untrusted_pagination_link_is_rejected() -> None:
    session = Session([Response(payload=[], headers={"Link": '<https://attacker.example/page-2>; rel="next"'})])
    client = GitHubClient(GitHubConfig(None, None, None, None), session=session)
    client.tokens.get = lambda installation_id: "installation-token"  # type: ignore[method-assign]
    with pytest.raises(GitHubAPIError, match="unsafe pagination"):
        client.list_open_pull_requests(456, "org", "repo")
    assert len(session.calls) == 1


@pytest.mark.parametrize(
    "payload",
    [
        {"id": 456, "app_slug": "reviewradar", "account": {"login": "org"}},
        {"id": 456, "app_id": 123, "account": {"login": "org"}},
        {"id": 456, "account": {"login": "org"}},
        {"id": 456, "app_id": None, "app_slug": None, "account": {"login": "org"}},
        {"id": 456, "app_id": "123", "app_slug": "reviewradar", "account": {"login": "org"}},
        {"id": 456, "app_id": 123, "app_slug": 9, "account": {"login": "org"}},
        ["not", "an", "installation"],
    ],
)
def test_installation_identity_validation_fails_closed(tmp_path: Path, payload) -> None:
    config = app_config(tmp_path)
    session = Session([Response(payload=payload)])
    client = GitHubClient(config, session=session)
    with pytest.raises(GitHubAPIError):
        client.validate_installation(456)


def test_installation_identity_accepts_matching_case_insensitive_slug(tmp_path: Path) -> None:
    config = app_config(tmp_path)
    session = Session([Response(payload={"id": 456, "app_id": 123, "app_slug": "ReviewRadar", "account": {"login": "org"}})])
    assert GitHubClient(config, session=session).validate_installation(456).app_id == 123


def test_failed_installation_validation_does_not_issue_or_cache_token(tmp_path: Path) -> None:
    config = app_config(tmp_path)
    session = Session([Response(payload={"id": 456, "app_id": 999, "app_slug": "reviewradar", "account": {"login": "org"}})])
    service = GitHubService(config, client=GitHubClient(config, session=session))
    with pytest.raises(GitHubAPIError):
        service.connect(456)
    assert [call[0] for call in session.calls] == ["GET"]
    assert service.client.tokens._tokens == {}


@pytest.mark.parametrize("value", ["<script>alert(1)</script>", '" onmouseover="alert(1)', "<img src=x onerror=alert(1)>"])
def test_ui_escapes_untrusted_pill_values(value: str) -> None:
    rendered = pill(value)
    assert value not in rendered
    assert "<script>" not in rendered


@pytest.mark.parametrize("value", ["javascript:alert(1)", "http://github.com/org/repo", "https://evil.example/org/repo", "https://user:pass@github.com/repo"])
def test_ui_rejects_unsafe_github_links(value: str) -> None:
    assert safe_github_url(value) is None


def test_live_ui_modules_do_not_interpolate_html() -> None:
    for path in ("reviewradar_ui/pull_requests.py", "reviewradar_ui/live_reviews.py"):
        source = Path(path).read_text(encoding="utf-8")
        assert "unsafe_allow_html=True" not in source
