from __future__ import annotations

import json
from argparse import Namespace
from pathlib import Path

import pytest

from reviewradar_github import app_jwt, token_manager
from reviewradar_github.client import GitHubClient
from reviewradar_github.errors import GitHubAPIError
from reviewradar_github.models import ChangedFile, DiffResult, GitHubPullRequest, GitHubRepository, Installation, PullRequestDetail
from scripts import github_smoke_test as smoke


CONFIG_NAMES = (
    "GITHUB_APP_ID",
    "GITHUB_APP_SLUG",
    "GITHUB_APP_PRIVATE_KEY_PATH",
    "GITHUB_APP_INSTALLATION_ID",
    "GITHUB_API_BASE_URL",
    "GITHUB_TRUSTED_API_HOSTS",
)


def clear_config(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in CONFIG_NAMES:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def no_live_side_effects(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*args, **kwargs):
        pytest.fail("live side effect invoked")

    monkeypatch.setattr(smoke, "GitHubService", forbidden)
    monkeypatch.setattr(GitHubClient, "_send", forbidden)
    monkeypatch.setattr(token_manager.InstallationTokenManager, "get", forbidden)
    monkeypatch.setattr(token_manager, "create_app_jwt", forbidden)
    monkeypatch.setattr(app_jwt, "create_app_jwt", forbidden)


def test_default_invocation_is_offline_and_blocks_live_execution(no_live_side_effects: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    clear_config(monkeypatch)
    assert smoke.main([]) == 2
    output = capsys.readouterr().out
    assert "offline-preflight" in output
    assert "no network request was made" in output


def test_help_does_not_make_network_requests(no_live_side_effects: None, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as raised:
        smoke.main(["--help"])
    assert raised.value.code == 0
    assert "--live" in capsys.readouterr().out


def test_live_requires_all_selection_and_confirmation_flags(no_live_side_effects: None, capsys: pytest.CaptureFixture[str]) -> None:
    assert smoke.main(["--live"]) == 2
    output = capsys.readouterr().out
    assert "--owner" in output
    assert "--repo" in output
    assert "--pr" in output
    assert "--confirm-repository" in output


@pytest.mark.parametrize(
    "args",
    [
        ["--live", "--owner", "org", "--repo", "repo", "--pr", "1", "--confirm-repository", "other/repo"],
        ["--live", "--owner", "org/name", "--repo", "repo", "--pr", "1", "--confirm-repository", "org/name/repo"],
        ["--live", "--owner", "org", "--repo", "repo", "--pr", "0", "--confirm-repository", "org/repo"],
        ["--live", "--owner", "org", "--repo", "repo", "--pr", "abc", "--confirm-repository", "org/repo"],
        ["--live", "--owner", "../..", "--repo", "repo", "--pr", "1", "--confirm-repository", "../../repo"],
    ],
)
def test_invalid_selection_is_blocked_without_configuration_or_network(args: list[str], no_live_side_effects: None, capsys: pytest.CaptureFixture[str]) -> None:
    assert smoke.main(args) == 2
    assert "BLOCKED" in capsys.readouterr().out


def test_missing_configuration_reports_names_only(no_live_side_effects: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    clear_config(monkeypatch)
    assert smoke.main([]) == 2
    output = capsys.readouterr().out
    assert "GITHUB_APP_ID" in output
    assert "GITHUB_APP_PRIVATE_KEY_PATH" in output
    assert "BEGIN PRIVATE KEY" not in output


def test_untrusted_api_url_is_reported_without_echoing_value(no_live_side_effects: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    clear_config(monkeypatch)
    monkeypatch.setenv("GITHUB_API_BASE_URL", "https://attacker.example/api")
    assert smoke.main([]) == 2
    output = capsys.readouterr().out
    assert "invalid configuration" in output
    assert "attacker.example" not in output


def test_private_key_contents_are_not_printed(no_live_side_effects: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    key_path = tmp_path / "app.pem"
    key_path.write_text("SUPER-SECRET-PRIVATE-KEY", encoding="utf-8")
    clear_config(monkeypatch)
    monkeypatch.setenv("GITHUB_APP_ID", "123")
    monkeypatch.setenv("GITHUB_APP_SLUG", "reviewradar")
    monkeypatch.setenv("GITHUB_APP_PRIVATE_KEY_PATH", str(key_path))
    monkeypatch.setenv("GITHUB_APP_INSTALLATION_ID", "456")
    assert smoke.main([]) == 2
    output = capsys.readouterr().out
    assert "SUPER-SECRET-PRIVATE-KEY" not in output
    assert str(key_path) not in output


def test_safe_errors_omit_sensitive_exception_text() -> None:
    error = smoke._safe_error(GitHubAPIError("authentication", "token=SUPER-SECRET", 401))
    assert error == {"category": "authentication", "status_code": 401}
    assert "SUPER-SECRET" not in json.dumps(error)


def test_report_writer_refuses_overwrite(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(smoke, "REPOSITORY_ROOT", tmp_path)
    fixed_uuid = type("FixedUUID", (), {"hex": "fixed"})()
    monkeypatch.setattr(smoke.uuid, "uuid4", lambda: fixed_uuid)
    report_path = smoke._write_report({"status": "PASS"})
    assert report_path.parent == (tmp_path / "reports" / "github_smoke_test").resolve()
    with pytest.raises(FileExistsError):
        smoke._write_report({"status": "FAIL"})


def test_report_writer_rejects_arbitrary_relative_and_absolute_destinations(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    for destination in (Path(".."), outside, Path("C:/outside")):
        with pytest.raises(ValueError):
            smoke._write_report({"status": "PASS"}, destination)
    assert not outside.exists()


def test_report_writer_uses_unique_names_for_repeated_invocations(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(smoke, "REPOSITORY_ROOT", tmp_path)
    first = smoke._write_report({"status": "PASS"})
    second = smoke._write_report({"status": "PASS"})
    assert first != second
    assert first.exists() and second.exists()


def test_report_writer_rejects_symlink_escape_when_supported(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    reports_link = tmp_path / "reports"
    try:
        reports_link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("directory symlinks are unavailable in this Windows test environment")
    monkeypatch.setattr(smoke, "REPOSITORY_ROOT", tmp_path)
    with pytest.raises(OSError):
        smoke._write_report({"status": "PASS"})
    assert not list(outside.iterdir())


def test_failed_authentication_stops_dependent_steps(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    class FakeService:
        def __init__(self, config):
            calls.append("construct")

        def connect(self, installation_id):
            calls.append("connect")
            raise GitHubAPIError("authentication", "sensitive token text")

        def list_repositories(self):
            calls.append("repositories")
            raise AssertionError("dependent step ran")

    monkeypatch.setattr(smoke, "GitHubService", FakeService)
    args = Namespace(owner="org", repo="repo", pr="1")
    config = Namespace(require_installation=lambda installation_id=None: 456)
    report = smoke._run_live(config, args)
    assert calls == ["construct", "connect"]
    assert report["steps"][0]["status"] == "FAIL"
    assert "sensitive token text" not in json.dumps(report)


def test_complete_success_sequence_uses_real_service_and_client_boundaries(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    events: list[str] = []

    class FakeTokens:
        def get(self, installation_id: int) -> str:
            events.append("app-jwt-generation")
            events.append("installation-token")
            return "INSTALLATION-TOKEN-SECRET"

    class FakeClient:
        def __init__(self) -> None:
            self.tokens = FakeTokens()

        def validate_installation(self, installation_id: int) -> Installation:
            events.append("installation-identity")
            return Installation(installation_id, 123, "reviewradar", "selected", "owner")

        def list_repositories(self, installation_id: int) -> tuple[GitHubRepository, ...]:
            events.append("repositories")
            return (GitHubRepository("owner", "disposable", "owner/disposable", True, "private", "main", "Python", "", None, "https://github.com/owner/disposable", 99),)

        def list_open_pull_requests(self, installation_id: int, owner: str, repo: str) -> tuple[GitHubPullRequest, ...]:
            events.append("pull-requests")
            return (GitHubPullRequest("owner", "disposable", 12, "Fix", "", "author", "open", False, "feature", "main", "a" * 40, "b" * 40, None, None, 1, 2, 1, "https://github.com/owner/disposable/pull/12"),)

        def get_pull_request_detail(self, installation_id: int, owner: str, repo: str, number: int) -> PullRequestDetail:
            events.extend(["changed-files", "bounded-diff"])
            pull = GitHubPullRequest("owner", "disposable", 12, "Fix", "", "author", "open", False, "feature", "main", "a" * 40, "b" * 40, None, None, 1, 2, 1, "https://github.com/owner/disposable/pull/12")
            file = ChangedFile("src/example.py", None, "modified", 1, 0, 1, "RAW-DIFF-SECRET", None, None)
            return PullRequestDetail(pull, (file,), DiffResult("RAW-DIFF-SECRET", True, False, "complete"))

    from reviewradar_github.service import GitHubService

    fake_client = FakeClient()
    monkeypatch.setattr(smoke, "GitHubService", lambda config: GitHubService(config, client=fake_client))
    monkeypatch.setattr(smoke, "REPOSITORY_ROOT", tmp_path)
    args = Namespace(owner="owner", repo="disposable", pr="12")
    config = Namespace(require_installation=lambda installation_id=None: 456)
    report = smoke._run_live(config, args)
    report_path = smoke._write_report(report)
    serialized = report_path.read_text(encoding="utf-8")

    assert events == ["installation-identity", "app-jwt-generation", "installation-token", "repositories", "pull-requests", "changed-files", "bounded-diff"], report
    assert [step["status"] for step in report["steps"]] == ["PASS"] * 6
    assert "RAW-DIFF-SECRET" not in serialized
    assert "INSTALLATION-TOKEN-SECRET" not in serialized
    assert "Authorization" not in serialized
    assert "owner/disposable" in serialized
    assert '"pull_request": 12' in serialized
