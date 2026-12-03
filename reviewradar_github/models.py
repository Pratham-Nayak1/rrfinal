"""Normalized, presentation-neutral GitHub response models."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


def _login(value: Any) -> str:
    if not isinstance(value, dict) or not isinstance(value.get("login"), str) or not value["login"].strip():
        raise ValueError("GitHub response is missing a valid account login")
    return value["login"]


def _required_string(payload: dict[str, Any], field: str) -> str:
    value = payload.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"GitHub response is missing a valid {field}")
    return value


def _optional_string(payload: dict[str, Any], field: str) -> str | None:
    value = payload.get(field)
    if value is not None and not isinstance(value, str):
        raise ValueError(f"GitHub response contains an invalid {field}")
    return value


def _optional_nonnegative_int(payload: dict[str, Any], field: str) -> int | None:
    value = payload.get(field)
    if value is not None and (not isinstance(value, int) or isinstance(value, bool) or value < 0):
        raise ValueError(f"GitHub response contains an invalid {field}")
    return value


def _required_nonnegative_int(payload: dict[str, Any], field: str) -> int:
    value = payload.get(field)
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"GitHub response is missing a valid {field}")
    return value


def _required_positive_int(payload: dict[str, Any], field: str) -> int:
    value = payload.get(field)
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise ValueError(f"GitHub response is missing a valid {field}")
    return value


@dataclass(frozen=True)
class Installation:
    id: int
    app_id: int | None
    app_slug: str | None
    repository_selection: str | None
    account: str

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "Installation":
        if not isinstance(payload, dict):
            raise TypeError("installation response must be an object")
        return cls(_required_positive_int(payload, "id"), payload.get("app_id"), payload.get("app_slug"), payload.get("repository_selection"), _login(payload.get("account")))


@dataclass(frozen=True)
class GitHubRepository:
    owner: str
    name: str
    full_name: str
    private: bool
    visibility: str
    default_branch: str
    language: str | None
    description: str
    updated_at: str | None
    html_url: str
    id: int = 0

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "GitHubRepository":
        if not isinstance(payload, dict):
            raise TypeError("repository response must be an object")
        owner = _login(payload.get("owner"))
        name = _required_string(payload, "name")
        full_name = _required_string(payload, "full_name")
        if full_name.casefold() != f"{owner}/{name}".casefold():
            raise ValueError("GitHub response contains an inconsistent repository identity")
        repository_id = _required_positive_int(payload, "id")
        private = payload.get("private")
        if not isinstance(private, bool):
            raise ValueError("GitHub response contains an invalid private flag")
        visibility = payload.get("visibility")
        if visibility is not None and not isinstance(visibility, str):
            raise ValueError("GitHub response contains an invalid visibility")
        default_branch = _required_string(payload, "default_branch")
        language = payload.get("language")
        if language is not None and not isinstance(language, str):
            raise ValueError("GitHub response contains an invalid language")
        description = payload.get("description")
        if description is not None and not isinstance(description, str):
            raise ValueError("GitHub response contains an invalid description")
        updated_at = _optional_string(payload, "updated_at")
        html_url = _optional_string(payload, "html_url")
        return cls(owner, name, full_name, private, visibility or ("private" if private else "public"), default_branch, language, description or "", updated_at, html_url or "", repository_id)


@dataclass(frozen=True)
class GitHubPullRequest:
    owner: str
    repository: str
    number: int
    title: str
    body: str
    author: str
    state: str
    draft: bool
    source_branch: str
    target_branch: str
    base_sha: str
    head_sha: str
    created_at: str | None
    updated_at: str | None
    changed_files: int | None
    additions: int | None
    deletions: int | None
    html_url: str

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "GitHubPullRequest":
        if not isinstance(payload, dict):
            raise TypeError("pull-request response must be an object")
        base = payload.get("base")
        head = payload.get("head")
        if not isinstance(base, dict) or not isinstance(head, dict):
            raise ValueError("GitHub response is missing base or head metadata")
        if "repo" in base and not isinstance(base.get("repo"), dict):
            raise ValueError("GitHub response contains invalid base repository metadata")
        repo = base.get("repo")
        repository_payload = payload.get("repository")
        if repository_payload is not None and not isinstance(repository_payload, dict):
            raise ValueError("GitHub response contains invalid repository metadata")
        repo = repo or repository_payload
        if not isinstance(repo, dict):
            raise ValueError("GitHub response is missing repository metadata")
        full_name = _required_string(repo, "full_name")
        owner, _, name = full_name.partition("/")
        if not owner or not name:
            raise ValueError("GitHub response contains an invalid repository identity")
        number = _required_positive_int(payload, "number")
        title = _required_string(payload, "title")
        author = _login(payload.get("user"))
        state = _required_string(payload, "state")
        draft = payload.get("draft", False)
        if not isinstance(draft, bool):
            raise ValueError("GitHub response contains an invalid draft flag")
        source_branch = _required_string(head, "ref")
        target_branch = _required_string(base, "ref")
        base_sha = _required_string(base, "sha")
        head_sha = _required_string(head, "sha")
        created_at = _optional_string(payload, "created_at")
        updated_at = _optional_string(payload, "updated_at")
        changed_files = _optional_nonnegative_int(payload, "changed_files")
        additions = _optional_nonnegative_int(payload, "additions")
        deletions = _optional_nonnegative_int(payload, "deletions")
        html_url = _optional_string(payload, "html_url")
        body = payload.get("body")
        if body is not None and not isinstance(body, str):
            raise ValueError("GitHub response contains an invalid body")
        return cls(owner, name, number, title, body or "", author, state, draft, source_branch, target_branch, base_sha, head_sha, created_at, updated_at, changed_files, additions, deletions, html_url or "")


@dataclass(frozen=True)
class ChangedFile:
    filename: str
    previous_filename: str | None
    status: str
    additions: int
    deletions: int
    changes: int
    patch: str | None
    blob_url: str | None
    raw_url: str | None

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "ChangedFile":
        if not isinstance(payload, dict):
            raise TypeError("changed-file response must be an object")
        filename = _required_string(payload, "filename")
        previous_filename = _optional_string(payload, "previous_filename")
        status = _required_string(payload, "status")
        additions = _required_nonnegative_int(payload, "additions")
        deletions = _required_nonnegative_int(payload, "deletions")
        changes = _required_nonnegative_int(payload, "changes")
        patch = _optional_string(payload, "patch")
        blob_url = _optional_string(payload, "blob_url")
        raw_url = _optional_string(payload, "raw_url")
        return cls(filename, previous_filename, status, additions, deletions, changes, patch, blob_url, raw_url)


@dataclass(frozen=True)
class DiffResult:
    text: str
    retrieved: bool
    truncated: bool
    status: str = "unavailable"


@dataclass(frozen=True)
class SourceFile:
    path: str
    sha: str
    size: int
    content: str
    repository_owner: str = ""
    repository_name: str = ""
    requested_ref: str = ""
    status: str = "complete"
    verified_commit_provenance: bool = False
    raw_bytes: bytes | None = None


@dataclass(frozen=True)
class PullRequestDetail:
    pull_request: GitHubPullRequest
    files: tuple[ChangedFile, ...]
    diff: DiffResult
