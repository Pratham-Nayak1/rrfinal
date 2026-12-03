from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from threading import Barrier, Event, Lock, Thread

import pytest
import requests

from reviewradar_github.client import GitHubClient
from reviewradar_github.config import GitHubConfig
from reviewradar_github.errors import GitHubAPIError
from reviewradar_github.models import DiffResult, GitHubPullRequest, GitHubRepository, Installation, PullRequestDetail
from reviewradar_github.service import GitHubService
from reviewradar_github.token_manager import InstallationTokenManager
from reviewradar_ui.components import safe_github_url


class Response:
    def __init__(self, payload=None, *, status_code=200, headers=None, chunks=None, stream_error=None):
        self.payload = payload
        self.status_code = status_code
        self.headers = headers or {}
        self.chunks = list(chunks or [])
        self.stream_error = stream_error
        self.closed = False
        self.yield_count = 0
        self.bytes_consumed = 0

    def json(self):
        return self.payload

    def iter_content(self, chunk_size=8192):
        for chunk in self.chunks:
            self.yield_count += 1
            self.bytes_consumed += len(chunk)
            yield chunk
        if self.stream_error:
            raise self.stream_error

    def close(self):
        self.closed = True


class Session:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, {**kwargs, "headers": dict(kwargs.get("headers", {}))}))
        return self.responses.pop(0)

    def post(self, url, **kwargs):
        self.calls.append(("POST", url, kwargs))
        return self.responses.pop(0)


def config(base_url="https://api.github.com", trusted=()):
    return GitHubConfig(None, None, None, None, base_url, trusted_api_hosts=trusted)


def client(responses, **kwargs):
    session = Session(responses)
    instance = GitHubClient(config(), session=session, **kwargs)
    instance.tokens.get = lambda installation_id: "installation-token"  # type: ignore[method-assign]
    return instance, session


def valid_pr(**overrides):
    payload = {
        "number": 7,
        "title": "Improve auth",
        "body": "description",
        "user": {"login": "maya"},
        "state": "open",
        "draft": False,
        "base": {"ref": "main", "sha": "base", "repo": {"full_name": "org/repo"}},
        "head": {"ref": "feature", "sha": "head"},
        "repository": {"full_name": "org/repo"},
        "html_url": "https://github.com/org/repo/pull/7",
    }
    payload.update(overrides)
    return payload


def valid_repo(**overrides):
    payload = {
        "id": 99,
        "name": "repo",
        "full_name": "org/repo",
        "owner": {"login": "org"},
        "private": True,
        "visibility": "private",
        "default_branch": "main",
        "language": "Python",
        "description": "repo",
        "html_url": "https://github.com/org/repo",
    }
    payload.update(overrides)
    return payload


def test_small_complete_diff_is_streamed_and_closed():
    response = Response(chunks=[b"small diff"])
    instance, session = client([response])
    result = instance.get_diff(456, "/repos/org/repo/pulls/7", max_diff_chars=100, max_diff_bytes=100)
    assert result.text == "small diff"
    assert result.status == "complete"
    assert result.truncated is False
    assert response.closed is True
    assert session.calls[0][2]["stream"] is True


def test_exact_byte_limit_is_complete_when_stream_ends_at_limit():
    response = Response(chunks=[b"12345"])
    result = client([response])[0].get_diff(456, "/pull", max_diff_chars=5, max_diff_bytes=5)
    assert result.text == "12345"
    assert result.status == "complete"
    assert response.yield_count == 1


def test_large_diff_stops_after_one_bounded_probe_and_marks_truncated():
    response = Response(chunks=[b"12345", b"67890", b"overflow", b"must-not-be-read"])
    result = client([response])[0].get_diff(456, "/pull", max_diff_chars=20, max_diff_bytes=10)
    assert result.text == "1234567890"
    assert result.status == "truncated"
    assert response.yield_count == 3
    assert response.closed is True


def test_large_diff_network_bytes_are_bounded_by_limit_plus_one_chunk():
    from reviewradar_github.client import DIFF_READ_CHUNK_BYTES

    response = Response(chunks=[b"a" * DIFF_READ_CHUNK_BYTES] * 3)
    result = client([response])[0].get_diff(456, "/pull", max_diff_chars=20_000, max_diff_bytes=10_000)
    assert result.truncated is True
    assert 10_000 < response.bytes_consumed <= 10_000 + DIFF_READ_CHUNK_BYTES


def test_diff_does_not_trust_incorrect_content_length():
    response = Response(headers={"Content-Length": "1"}, chunks=[b"abcdef"])
    result = client([response])[0].get_diff(456, "/pull", max_diff_chars=10, max_diff_bytes=10)
    assert result.text == "abcdef"
    assert result.status == "complete"


def test_empty_diff_is_distinguished():
    result = client([Response(chunks=[])])[0].get_diff(456, "/pull", max_diff_chars=10, max_diff_bytes=10)
    assert result.retrieved is False
    assert result.status == "empty"


def test_unavailable_diff_is_distinguished_from_empty_diff():
    result = client([Response(status_code=404)])[0].get_diff(456, "/pull", max_diff_chars=10, max_diff_bytes=10)
    assert result.retrieved is False
    assert result.status == "unavailable"


@pytest.mark.parametrize("error", [requests.ConnectionError("stream failed"), requests.Timeout("stream timed out")])
def test_stream_failure_is_controlled_and_closes_response(error):
    response = Response(chunks=[b"partial"], stream_error=error)
    with pytest.raises(GitHubAPIError, match="diff stream"):
        client([response])[0].get_diff(456, "/pull", max_diff_chars=100, max_diff_bytes=100)
    assert response.closed is True


def test_invalid_utf8_is_controlled_and_closes_response():
    response = Response(chunks=[b"valid\xff"])
    with pytest.raises(GitHubAPIError, match="UTF-8"):
        client([response])[0].get_diff(456, "/pull", max_diff_chars=100, max_diff_bytes=100)
    assert response.closed is True


@pytest.mark.parametrize("payload", [None, {"repositories": "not-a-list"}, {"repositories": ["not-an-object"]}])
def test_malformed_repository_responses_are_controlled(payload):
    with pytest.raises(GitHubAPIError, match="malformed"):
        client([Response(payload=payload)])[0].list_repositories(456)


@pytest.mark.parametrize(
    "change",
    [
        {"base": None},
        {"head": None},
        {"base": {"ref": "main", "sha": "base", "repo": None}},
        {"user": None},
        {"number": "7"},
        {"title": None},
        {"base": {"ref": "main", "sha": "base", "repo": {"full_name": "org/repo"}}, "head": {"ref": "feature"}},
    ],
)
def test_malformed_pull_request_responses_are_controlled(change):
    payload = valid_pr()
    payload.update(change)
    with pytest.raises(GitHubAPIError, match="malformed"):
        client([Response(payload=[payload])])[0].list_open_pull_requests(456, "org", "repo")


def test_missing_repository_id_is_rejected():
    payload = valid_repo()
    payload.pop("id")
    with pytest.raises(GitHubAPIError, match="malformed"):
        client([Response(payload={"repositories": [payload]})])[0].list_repositories(456)


def test_invalid_changed_file_response_is_controlled():
    with pytest.raises(GitHubAPIError, match="malformed"):
        client([
            Response(payload=valid_pr()),
            Response(payload=[{"filename": "x.py", "status": "modified", "additions": "one", "deletions": 0, "changes": 1}]),
        ])[0].get_pull_request_detail(456, "org", "repo", 7)


def test_wrong_top_level_pull_request_response_is_controlled():
    with pytest.raises(GitHubAPIError, match="malformed"):
        client([Response(payload={"pulls": []})])[0].list_open_pull_requests(456, "org", "repo")


class TokenStub:
    def __init__(self, values, error=None):
        self.values = iter(values)
        self.error = error
        self.invalidated = []

    def get(self, installation_id):
        if self.error:
            raise self.error
        return next(self.values)

    def invalidate(self, installation_id):
        self.invalidated.append(installation_id)


def test_401_refreshes_once_and_retries_with_new_token():
    first = Response(status_code=401)
    second = Response(payload=[])
    instance, session = client([first, second], max_retries=0)
    tokens = TokenStub(["old-token", "new-token"])
    instance.tokens = tokens
    assert instance.list_open_pull_requests(456, "org", "repo") == ()
    assert tokens.invalidated == [456]
    assert session.calls[0][2]["headers"]["Authorization"] == "Bearer old-token"
    assert session.calls[1][2]["headers"]["Authorization"] == "Bearer new-token"
    assert len(session.calls) == 2


def test_second_401_returns_controlled_error_after_one_retry():
    instance, session = client([Response(status_code=401), Response(status_code=401)], max_retries=3)
    tokens = TokenStub(["old-token", "new-token"])
    instance.tokens = tokens
    with pytest.raises(GitHubAPIError, match="authentication"):
        instance.list_open_pull_requests(456, "org", "repo")
    assert len(session.calls) == 2


def test_401_refresh_failure_is_controlled():
    instance, _ = client([Response(status_code=401)], max_retries=0)
    instance.tokens = TokenStub([], GitHubAPIError("authentication", "refresh failed"))
    with pytest.raises(GitHubAPIError, match="refresh failed"):
        instance.list_open_pull_requests(456, "org", "repo")


@pytest.mark.parametrize("status", [403, 404, 422])
def test_non_401_errors_do_not_refresh(status):
    instance, session = client([Response(status_code=status)], max_retries=2)
    tokens = TokenStub(["old-token"])
    instance.tokens = tokens
    with pytest.raises(GitHubAPIError):
        instance.list_open_pull_requests(456, "org", "repo")
    assert tokens.invalidated == []
    assert len(session.calls) == 1


def test_rate_limit_retry_after_is_bounded_and_injected_sleep_is_used():
    sleeps = []
    instance, _ = client([Response(status_code=429, headers={"Retry-After": "2"}), Response(payload=[])], sleep=sleeps.append)
    assert instance.list_open_pull_requests(456, "org", "repo") == ()
    assert sleeps == [2.0]


def test_rate_limit_reset_timestamp_is_used_without_real_sleep():
    sleeps = []
    instance, _ = client([Response(status_code=403, headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "105"}), Response(payload=[])], sleep=sleeps.append, clock=lambda: 100.0)
    assert instance.list_open_pull_requests(456, "org", "repo") == ()
    assert sleeps == [5.0]


def test_http_date_retry_after_uses_injected_clock():
    sleeps = []
    retry_at = datetime.fromtimestamp(105, timezone.utc)
    header = format_datetime(retry_at, usegmt=True)
    instance, _ = client([Response(status_code=429, headers={"Retry-After": header}), Response(payload=[])], sleep=sleeps.append, clock=lambda: 100.0)
    assert instance.list_open_pull_requests(456, "org", "repo") == ()
    assert sleeps == [5.0]


def test_past_http_date_retry_after_retries_without_wait():
    sleeps = []
    header = format_datetime(datetime.fromtimestamp(95, timezone.utc), usegmt=True)
    instance, _ = client([Response(status_code=429, headers={"Retry-After": header}), Response(payload=[])], sleep=sleeps.append, clock=lambda: 100.0)
    assert instance.list_open_pull_requests(456, "org", "repo") == ()
    assert sleeps == [0.0]


def test_secondary_rate_limit_is_retried():
    sleeps = []
    instance, _ = client([Response(status_code=403, headers={"Retry-After": "0"}), Response(payload=[])], sleep=sleeps.append)
    assert instance.list_open_pull_requests(456, "org", "repo") == ()
    assert sleeps == [0.0]


@pytest.mark.parametrize("headers", [{"Retry-After": "not-a-delay"}, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "bad"}])
def test_unusable_rate_limit_metadata_is_not_invented(headers):
    sleeps = []
    instance, session = client([Response(status_code=429, headers=headers)], sleep=sleeps.append)
    with pytest.raises(GitHubAPIError, match="rate limit"):
        instance.list_open_pull_requests(456, "org", "repo")
    assert sleeps == []
    assert len(session.calls) == 1


def test_excessive_rate_limit_wait_is_rejected():
    sleeps = []
    instance, _ = client([Response(status_code=429, headers={"Retry-After": "61"})], sleep=sleeps.append, max_rate_limit_wait=60)
    with pytest.raises(GitHubAPIError, match="rate limit"):
        instance.list_open_pull_requests(456, "org", "repo")
    assert sleeps == []


def test_rate_limit_retry_budget_is_bounded():
    sleeps = []
    instance, session = client([Response(status_code=429, headers={"Retry-After": "1"}), Response(status_code=429, headers={"Retry-After": "1"})], max_retries=1, sleep=sleeps.append)
    with pytest.raises(GitHubAPIError, match="rate limit"):
        instance.list_open_pull_requests(456, "org", "repo")
    assert sleeps == [1.0]
    assert len(session.calls) == 2


def test_pagination_cycle_and_duplicate_are_rejected():
    link = '<https://api.github.com/installation/repositories?page=1>; rel="next"'
    instance, session = client([Response(payload={"repositories": []}, headers={"Link": link})])
    with pytest.raises(GitHubAPIError, match="cycle"):
        instance.list_repositories(456)
    assert len(session.calls) == 1


def test_two_page_pagination_cycle_is_rejected():
    first = '<https://api.github.com/installation/repositories?page=2>; rel="next"'
    second = '<https://api.github.com/installation/repositories?page=1>; rel="next"'
    instance, session = client([Response(payload={"repositories": []}, headers={"Link": first}), Response(payload={"repositories": []}, headers={"Link": second})])
    with pytest.raises(GitHubAPIError, match="cycle"):
        instance.list_repositories(456)
    assert len(session.calls) == 2


def test_pagination_path_and_host_are_validated():
    config_value = GitHubConfig(None, None, None, None, "https://ghe.example/api/v3", trusted_api_hosts=("ghe.example",))
    unsafe = '<https://ghe.example/other?page=2>; rel="next"'
    session = Session([Response(payload={"repositories": []}, headers={"Link": unsafe})])
    instance = GitHubClient(config_value, session=session)
    instance.tokens.get = lambda installation_id: "token"  # type: ignore[method-assign]
    with pytest.raises(GitHubAPIError, match="unsafe pagination"):
        instance.list_repositories(456)


def test_malformed_pagination_link_is_rejected():
    session = Session([Response(payload=[], headers={"Link": '<>; rel="next"'})])
    instance, _ = client(session.responses)
    with pytest.raises(GitHubAPIError, match="unsafe pagination"):
        instance.list_open_pull_requests(456, "org", "repo")


def test_pagination_key_preserves_cursor_values_and_normalizes_order():
    instance = GitHubClient(config(), session=Session([]))
    first = instance._pagination_key("https://api.github.com/items?cursor=one&limit=100", {})
    reordered = instance._pagination_key("https://api.github.com/items?limit=100&cursor=one", {})
    second = instance._pagination_key("https://api.github.com/items?cursor=two&limit=100", {})
    assert first == reordered
    assert first != second


def test_cursor_pagination_fetches_distinct_cursor_pages():
    first_link = '<https://api.github.com/items?cursor=one&limit=100>; rel="next"'
    second_link = '<https://api.github.com/items?limit=100&cursor=two>; rel="next"'
    session = Session([
        Response(payload=[{"id": 1}], headers={"Link": first_link}),
        Response(payload=[{"id": 2}], headers={"Link": second_link}),
        Response(payload=[{"id": 3}]),
    ])
    instance = GitHubClient(config(), session=session)
    instance.tokens.get = lambda installation_id: "token"  # type: ignore[method-assign]
    assert instance._paginate("/items", 456) == [{"id": 1}, {"id": 2}, {"id": 3}]
    assert len(session.calls) == 3


def repository_model(repository_id=99, owner="org", name="repo"):
    return GitHubRepository(owner, name, f"{owner}/{name}", True, "private", "main", "Python", "repo", None, f"https://github.com/{owner}/{name}", repository_id)


def pull_request_model(owner="org", repository="repo", number=7):
    return GitHubPullRequest(owner, repository, number, "title", "", "maya", "open", False, "feature", "main", "base", "head", None, None, 1, 1, 0, "https://github.com/org/repo/pull/7")


class ServiceClient:
    class Tokens:
        def get(self, installation_id):
            return "token"

    def __init__(self, repositories, pull_requests=(), detail=None, refresh_error=None):
        self.tokens = self.Tokens()
        self.repositories = list(repositories)
        self.pull_requests = tuple(pull_requests)
        self.detail = detail or PullRequestDetail(pull_request_model(), (), DiffResult("", False, False))
        self.refresh_error = refresh_error
        self.calls = []

    def validate_installation(self, installation_id):
        return Installation(installation_id, 123, "reviewradar", "selected", "org")

    def list_repositories(self, installation_id):
        self.calls.append(("repositories", installation_id))
        if self.refresh_error:
            raise self.refresh_error
        return tuple(self.repositories.pop(0) if isinstance(self.repositories[0], tuple) else self.repositories)

    def list_open_pull_requests(self, installation_id, owner, repo):
        self.calls.append(("pulls", owner, repo))
        return self.pull_requests

    def get_pull_request_detail(self, installation_id, owner, repo, number):
        self.calls.append(("detail", owner, repo, number))
        return self.detail


def connected_service(fake_client):
    service = GitHubService(GitHubConfig(123, "reviewradar", None, None), client=fake_client)
    service.connect(456)
    service.list_repositories()
    return service


def test_authorized_repository_and_pr_succeed_case_insensitively():
    pr = pull_request_model()
    fake = ServiceClient((repository_model(),), (pr,))
    service = connected_service(fake)
    assert service.list_open_pull_requests("ORG", "REPO")[0].number == 7
    assert service.get_pull_request_detail("ORG", "REPO", 7).pull_request.number == 7


def test_unauthorized_repository_is_rejected_before_network_request():
    fake = ServiceClient((repository_model(),))
    service = connected_service(fake)
    before = len(fake.calls)
    with pytest.raises(GitHubAPIError, match="not authorized"):
        service.list_open_pull_requests("other", "repo")
    assert len(fake.calls) == before


def test_wrong_repository_id_is_rejected():
    fake = ServiceClient((repository_model(),))
    service = connected_service(fake)
    with pytest.raises(GitHubAPIError, match="identity"):
        service.list_open_pull_requests("org", "repo", repository_id=100)


def test_pr_from_another_repository_is_rejected():
    fake = ServiceClient((repository_model(),), (pull_request_model("other", "repo"),))
    service = connected_service(fake)
    with pytest.raises(GitHubAPIError, match="unexpected repository"):
        service.list_open_pull_requests("org", "repo")


def test_unknown_pr_and_changed_detail_are_rejected_before_network_request():
    fake = ServiceClient((repository_model(),), ())
    service = connected_service(fake)
    service.list_open_pull_requests("org", "repo")
    before = len(fake.calls)
    with pytest.raises(GitHubAPIError, match="not authorized"):
        service.get_pull_request_detail("org", "repo", 99)
    assert len(fake.calls) == before


def test_authorization_refresh_revocation_clears_stale_scope():
    fake = ServiceClient([(repository_model(),), ()])
    service = GitHubService(GitHubConfig(123, "reviewradar", None, None), client=fake)
    service.connect(456)
    service.list_repositories()
    service.list_repositories()
    with pytest.raises(GitHubAPIError, match="not authorized"):
        service.list_open_pull_requests("org", "repo")


def test_failed_authorization_refresh_does_not_retain_stale_scope():
    fake = ServiceClient([(repository_model(),), ()])
    service = GitHubService(GitHubConfig(123, "reviewradar", None, None), client=fake)
    service.connect(456)
    service.list_repositories()
    fake.refresh_error = GitHubAPIError("network", "refresh failed")
    with pytest.raises(GitHubAPIError, match="refresh failed"):
        service.list_repositories()
    with pytest.raises(GitHubAPIError, match="not authorized"):
        service.list_open_pull_requests("org", "repo")


def test_same_installation_token_refresh_is_serialized():
    manager = InstallationTokenManager(config())
    started = Event()
    release = Event()
    calls = []

    def refresh(installation_id):
        calls.append(installation_id)
        started.set()
        release.wait(timeout=2)
        return "shared-token", datetime.now(timezone.utc) + timedelta(hours=1)

    manager._request_token = refresh  # type: ignore[method-assign]
    results = []
    threads = [Thread(target=lambda: results.append(manager.get(456))) for _ in range(5)]
    for thread in threads:
        thread.start()
    assert started.wait(timeout=2)
    release.set()
    for thread in threads:
        thread.join(timeout=2)
    assert results == ["shared-token"] * 5
    assert calls == [456]


def test_different_installations_refresh_independently():
    manager = InstallationTokenManager(config())
    barrier = Barrier(2)
    calls = []
    guard = Lock()

    def refresh(installation_id):
        barrier.wait(timeout=2)
        with guard:
            calls.append(installation_id)
        return f"token-{installation_id}", datetime.now(timezone.utc) + timedelta(hours=1)

    manager._request_token = refresh  # type: ignore[method-assign]
    results = []
    threads = [Thread(target=lambda installation_id=installation_id: results.append(manager.get(installation_id)), args=()) for installation_id in (1, 2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=2)
    assert sorted(results) == ["token-1", "token-2"]
    assert sorted(calls) == [1, 2]


def test_refresh_failure_does_not_corrupt_cache():
    manager = InstallationTokenManager(config())
    manager._request_token = lambda installation_id: (_ for _ in ()).throw(GitHubAPIError("network", "refresh failed"))  # type: ignore[method-assign]
    with pytest.raises(GitHubAPIError):
        manager.get(456)
    assert manager._tokens == {}


def test_concurrent_401s_invalidate_only_the_failed_token():
    manager = InstallationTokenManager(config())
    manager._tokens[456] = ("token-a", datetime.now(timezone.utc) + timedelta(hours=1))
    refresh_calls = []

    def refresh(installation_id):
        refresh_calls.append(installation_id)
        return "token-b", datetime.now(timezone.utc) + timedelta(hours=1)

    manager._request_token = refresh  # type: ignore[method-assign]

    class ConcurrentSession:
        def __init__(self):
            self.barrier = Barrier(2)
            self.lock = Lock()
            self.calls = []
            self.first_requests = 0

        def request(self, method, url, **kwargs):
            with self.lock:
                self.calls.append({**kwargs, "headers": dict(kwargs.get("headers", {}))})
                self.first_requests += 1
                first = self.first_requests <= 2
            if first:
                self.barrier.wait(timeout=2)
                return Response(status_code=401)
            return Response(payload=[])

    session = ConcurrentSession()
    instance = GitHubClient(config(), session=session, max_retries=0)
    instance.tokens = manager
    errors = []

    def run():
        try:
            instance.list_open_pull_requests(456, "org", "repo")
        except Exception as exc:  # pragma: no cover - assertion below reports unexpected worker failures
            errors.append(exc)

    threads = [Thread(target=run) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=2)
    assert errors == []
    assert refresh_calls == [456]
    assert len(session.calls) == 4
    assert [call["headers"]["Authorization"] for call in session.calls] == ["Bearer token-a", "Bearer token-a", "Bearer token-b", "Bearer token-b"]


def test_service_serializes_authorization_refresh_publication():
    first_started = Event()
    release_first = Event()
    second_called = Event()
    calls = []
    lock = Lock()

    class RefreshClient(ServiceClient):
        def list_repositories(self, installation_id):
            with lock:
                calls.append(len(calls) + 1)
                call_number = calls[-1]
            if call_number == 1:
                first_started.set()
                release_first.wait(timeout=2)
                return (repository_model(repository_id=1),)
            second_called.set()
            return (repository_model(repository_id=2, name="new-repo"),)

    fake = RefreshClient(())
    service = GitHubService(GitHubConfig(123, "reviewradar", None, None), client=fake)
    service.connect(456)
    results = []
    threads = [Thread(target=lambda: results.append(service.list_repositories())) for _ in range(2)]
    for thread in threads[:1]:
        thread.start()
    assert first_started.wait(timeout=2)
    threads[1].start()
    assert not second_called.wait(timeout=0.1)
    release_first.set()
    for thread in threads:
        thread.join(timeout=2)
    assert second_called.is_set()
    assert service._authorized_repositories == {"org/new-repo": 2}
    assert len(results) == 2


@pytest.mark.parametrize(
    "value",
    [
        "http://github.com/org/repo",
        "https://github.com:444/org/repo",
        "https://user:pass@github.com/org/repo",
        "https://[bad",
        "https:///org/repo",
        "https://github.com/org/repo#fragment",
        "https://github.com.attacker.example/org/repo",
        "https://evil.github.com.attacker.example/org/repo",
    ],
)
def test_ui_url_validation_rejects_malformed_or_untrusted_values(value):
    assert safe_github_url(value) is None


@pytest.mark.parametrize("value", ["https://github.com/org/repo", "https://github.com:443/org/repo"])
def test_ui_url_validation_accepts_legitimate_github_values(value):
    assert safe_github_url(value) == value

