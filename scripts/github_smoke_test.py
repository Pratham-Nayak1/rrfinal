"""Controlled, read-only GitHub App smoke-test harness.

The default invocation performs only offline preflight. Live execution requires
an explicit opt-in, repository/PR selection, and an exact confirmation value.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from reviewradar_github.client import GitHubClient
from reviewradar_github.config import GitHubConfig, GitHubConfigurationError
from reviewradar_github.errors import GitHubAPIError
from reviewradar_github.service import GitHubService


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
REPORT_RELATIVE_DIRECTORY = Path("reports") / "github_smoke_test"
_PR_NUMBER = re.compile(r"^[0-9]+$")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run an explicitly authorized, read-only GitHub App smoke test.")
    parser.add_argument("--live", action="store_true", help="Authorize live GitHub requests; omitted means offline preflight only.")
    parser.add_argument("--owner", help="Explicit disposable-test repository owner.")
    parser.add_argument("--repo", help="Explicit disposable-test repository name.")
    parser.add_argument("--pr", help="Explicit pull-request number.")
    parser.add_argument("--confirm-repository", help="Must exactly match OWNER/REPOSITORY.")
    return parser


def _step(name: str, status: str, summary: str, *, duration: float | None = None, **metadata: Any) -> dict[str, Any]:
    result: dict[str, Any] = {"step": name, "status": status, "summary": summary}
    if duration is not None:
        result["duration_seconds"] = round(duration, 3)
    if metadata:
        result["metadata"] = metadata
    return result


def _safe_error(exc: BaseException) -> dict[str, Any]:
    if isinstance(exc, GitHubAPIError):
        result: dict[str, Any] = {"category": exc.kind}
        if exc.status_code is not None:
            result["status_code"] = exc.status_code
        return result
    if isinstance(exc, GitHubConfigurationError):
        return {"category": "configuration"}
    return {"category": "unexpected"}


def _selection_errors(args: argparse.Namespace) -> list[str]:
    errors: list[str] = []
    if not args.owner:
        errors.append("--owner")
    if not args.repo:
        errors.append("--repo")
    if not args.pr:
        errors.append("--pr")
    if not args.confirm_repository:
        errors.append("--confirm-repository")
    if errors:
        return errors
    if args.confirm_repository != f"{args.owner}/{args.repo}":
        return ["--confirm-repository must exactly match OWNER/REPOSITORY"]
    if args.owner != args.owner.strip() or args.repo != args.repo.strip():
        return ["repository identifiers must not have leading or trailing whitespace"]
    if args.confirm_repository != args.confirm_repository.strip():
        return ["--confirm-repository must not have surrounding whitespace"]
    try:
        GitHubClient._quote_repository_component(args.owner, "owner")
        GitHubClient._quote_repository_component(args.repo, "repository")
    except GitHubAPIError:
        return ["invalid repository identifier"]
    if not _PR_NUMBER.fullmatch(args.pr):
        return ["--pr must be a positive integer"]
    try:
        if int(args.pr) <= 0:
            return ["--pr must be a positive integer"]
    except ValueError:
        return ["--pr must be a positive integer"]
    return []


def _private_key_is_readable(config: GitHubConfig) -> bool:
    if config.private_key_path is None or not config.private_key_path.is_file():
        return False
    try:
        with config.private_key_path.open("rb") as handle:
            handle.read(1)
    except OSError:
        return False
    return True


def _configuration_preflight() -> tuple[GitHubConfig | None, list[str], dict[str, Any]]:
    try:
        config = GitHubConfig.from_env()
    except GitHubConfigurationError:
        return None, [], {"category": "invalid configuration"}
    missing = config.missing()
    if not config.installation_id:
        missing.append("GITHUB_APP_INSTALLATION_ID")
    if config.private_key_path and not _private_key_is_readable(config):
        missing.append("readable private key file (GITHUB_APP_PRIVATE_KEY_PATH)")
    if missing:
        return None, list(dict.fromkeys(missing)), {}
    return config, [], {}


def _print_report(report: dict[str, Any]) -> None:
    print(json.dumps(report, indent=2, sort_keys=False))


def _report_directory() -> Path:
    root = REPOSITORY_ROOT.resolve()
    raw_directory = root / REPORT_RELATIVE_DIRECTORY
    for parent in (root, root / "reports", raw_directory):
        if parent.is_symlink():
            raise OSError("report directory contains a symlink")
    raw_directory.mkdir(parents=True, exist_ok=True)
    directory = raw_directory.resolve()
    if directory != raw_directory or root not in directory.parents:
        raise OSError("report directory escapes the repository")
    return directory


def _write_report(report: dict[str, Any], directory: Path | None = None) -> Path:
    if directory is not None:
        raise ValueError("report destination is fixed by the harness")
    directory = _report_directory()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = directory / f"github-smoke-{stamp}-{uuid.uuid4().hex}.json"
    with path.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")
    return path


def _run_live(config: GitHubConfig, args: argparse.Namespace) -> dict[str, Any]:
    report: dict[str, Any] = {"mode": "live-read-only", "repository": f"{args.owner}/{args.repo}", "pull_request": int(args.pr), "steps": []}
    service = GitHubService(config)

    started = time.monotonic()
    try:
        installation = service.connect(config.require_installation())
    except Exception as exc:
        report["steps"].append(_step("authentication and installation identity", "FAIL", "Existing GitHub service authentication failed", duration=time.monotonic() - started, error=_safe_error(exc)))
        return report
    report["steps"].append(_step("authentication and installation identity", "PASS", "App authentication, token exchange, and installation identity validation succeeded", duration=time.monotonic() - started, account=installation.account))

    started = time.monotonic()
    try:
        repositories = service.list_repositories()
        selected = next((item for item in repositories if item.owner.casefold() == args.owner.casefold() and item.name.casefold() == args.repo.casefold()), None)
        if selected is None:
            raise GitHubAPIError("permission", "selected repository is not accessible")
    except Exception as exc:
        report["steps"].append(_step("installation repository authorization", "FAIL", "Selected repository was not confirmed as installation-accessible", duration=time.monotonic() - started, error=_safe_error(exc)))
        return report
    report["steps"].append(_step("installation repository authorization", "PASS", "Selected repository is accessible to the installation", duration=time.monotonic() - started, accessible_repository_count=len(repositories)))

    report["steps"].append(_step("repository metadata", "PASS", "Selected repository identity matched the explicit selection", repository_id=selected.id, private=selected.private))

    started = time.monotonic()
    try:
        pull_requests = service.list_open_pull_requests(selected.owner, selected.name, repository_id=selected.id)
        selected_pr = next((item for item in pull_requests if item.number == int(args.pr)), None)
        if selected_pr is None:
            raise GitHubAPIError("not_found", "selected pull request was not found among open pull requests")
    except Exception as exc:
        report["steps"].append(_step("pull-request metadata", "FAIL", "Selected pull request was not confirmed", duration=time.monotonic() - started, error=_safe_error(exc)))
        return report
    report["steps"].append(_step("pull-request metadata", "PASS", "Selected pull request identity matched the explicit selection", duration=time.monotonic() - started, number=selected_pr.number, state=selected_pr.state))

    started = time.monotonic()
    try:
        detail = service.get_pull_request_detail(selected.owner, selected.name, selected_pr.number, repository_id=selected.id)
    except Exception as exc:
        report["steps"].append(_step("changed-file metadata", "FAIL", "Pull-request detail retrieval failed", duration=time.monotonic() - started, error=_safe_error(exc)))
        return report
    report["steps"].append(_step("changed-file metadata", "PASS", "Changed-file metadata retrieved through the existing service", duration=time.monotonic() - started, changed_file_count=len(detail.files), files=[{"filename": item.filename, "status": item.status} for item in detail.files]))

    diff = detail.diff
    report["steps"].append(_step("bounded diff", "PASS" if diff.status != "unavailable" else "FAIL", "Bounded diff retrieval completed" if diff.status != "unavailable" else "Bounded diff was unavailable", diff_status=diff.status, retrieved=diff.retrieved, truncated=diff.truncated, displayed_characters=len(diff.text)))
    return report


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    report: dict[str, Any] = {"mode": "offline-preflight" if not args.live else "live-read-only", "steps": []}

    if not args.live:
        config, missing, config_error = _configuration_preflight()
        if config_error:
            report["steps"].append(_step("configuration preflight", "FAIL", "Configuration could not be validated", error=config_error))
        elif missing:
            report["steps"].append(_step("configuration preflight", "BLOCKED", "Required configuration is incomplete", missing_configuration=missing))
        else:
            report["steps"].append(_step("configuration preflight", "PASS", "Configuration is locally valid; no authentication was attempted"))
        report["steps"].append(_step("live-execution safeguard", "BLOCKED", "Live execution requires the explicit --live flag; no network request was made"))
        _print_report(report)
        return 2

    selection_errors = _selection_errors(args)
    if selection_errors:
        report["steps"].append(_step("live-execution safeguard", "BLOCKED", "Explicit repository and pull-request selection was not accepted", requirements=selection_errors))
        _print_report(report)
        return 2

    config, missing, config_error = _configuration_preflight()
    if config_error:
        report["steps"].append(_step("configuration preflight", "FAIL", "Configuration could not be validated", error=config_error))
        _print_report(report)
        return 2
    if missing:
        report["steps"].append(_step("configuration preflight", "BLOCKED", "Required configuration is incomplete", missing_configuration=missing))
        _print_report(report)
        return 2

    report = _run_live(config, args)
    report_path = _write_report(report)
    _print_report({**report, "report_path": str(report_path)})
    return 0 if all(step["status"] == "PASS" for step in report["steps"]) else 1


if __name__ == "__main__":
    sys.exit(main())
