"""Strict, immutable contracts for offline AI review."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
import hashlib
import json
from pathlib import PurePosixPath
from typing import Any, Mapping


MAX_FINDINGS = 50
MAX_FIELD_CHARS = 4_000
MAX_EVIDENCE_CHARS = 400
MAX_CONTEXT_ITEMS = 40


class ReviewerIdentity(StrEnum):
    BUG_SECURITY = "bug_security"
    ARCHITECTURE_MAINTAINABILITY = "architecture_maintainability"


class ReviewStatus(StrEnum):
    COMPLETED = "completed"
    ABSTAINED = "abstained"
    FAILED = "failed"


class VerificationStatus(StrEnum):
    VERIFIED = "verified"
    PARTIALLY_VERIFIED = "partially_verified"
    UNVERIFIED = "unverified"
    REJECTED = "rejected"


class Severity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"
    UNKNOWN = "unknown"


class Confidence(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


def _text(value: Any, field_name: str, *, optional: bool = False, limit: int = MAX_FIELD_CHARS) -> str | None:
    if value is None and optional:
        return None
    if not isinstance(value, str) or not value.strip() or len(value) > limit or any((ord(char) < 32 and char not in "\r\n\t") or ord(char) == 127 or 0xD800 <= ord(char) <= 0xDFFF for char in value):
        raise ValueError(f"invalid {field_name}")
    return value


def _path(value: Any, field_name: str = "file_path") -> str:
    value = _text(value, field_name, limit=1_000)
    if value is None or "\\" in value or value.startswith("/") or any(part in {"", ".", ".."} for part in value.split("/")):
        raise ValueError(f"invalid {field_name}")
    parts = PurePosixPath(value).parts
    if not parts or any(part in {"", ".", ".."} for part in parts) or any(":" in part for part in parts):
        raise ValueError(f"invalid {field_name}")
    return value


def _line(value: Any, field_name: str, *, optional: bool = False) -> int | None:
    if value is None and optional:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"invalid {field_name}")
    return value


def _strict_mapping(payload: Mapping[str, Any], allowed: set[str]) -> None:
    unexpected = set(payload) - allowed
    if unexpected:
        raise ValueError(f"unexpected fields: {sorted(unexpected)}")


def _canonical_hash(payload: Any) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class SnapshotIdentity:
    repository_owner: str
    repository_name: str
    repository_id: int | None
    pull_request_number: int
    requested_head_sha: str
    base_sha: str | None
    snapshot_id: str

    @classmethod
    def create(cls, owner: str, repository: str, number: int, head_sha: str, base_sha: str | None = None, repository_id: int | None = None) -> "SnapshotIdentity":
        owner = _text(owner, "repository_owner", limit=200)
        repository = _text(repository, "repository_name", limit=200)
        head_sha = _text(head_sha, "requested_head_sha", limit=200)
        base_sha = _text(base_sha, "base_sha", optional=True, limit=200)
        if isinstance(number, bool) or not isinstance(number, int) or number <= 0:
            raise ValueError("invalid pull_request_number")
        if repository_id is not None and (isinstance(repository_id, bool) or not isinstance(repository_id, int) or repository_id <= 0):
            raise ValueError("invalid repository_id")
        values = {"owner": owner, "repository": repository, "number": number, "head": head_sha, "base": base_sha, "repository_id": repository_id}
        return cls(owner, repository, repository_id, number, head_sha, base_sha, _canonical_hash(values))

    def bind_sources(self, manifest: list[dict[str, Any]]) -> "SnapshotIdentity":
        values = {
            "owner": self.repository_owner,
            "repository": self.repository_name,
            "repository_id": self.repository_id,
            "number": self.pull_request_number,
            "head": self.requested_head_sha,
            "base": self.base_sha,
            "sources": manifest,
        }
        return SnapshotIdentity(self.repository_owner, self.repository_name, self.repository_id, self.pull_request_number, self.requested_head_sha, self.base_sha, _canonical_hash(values))


@dataclass(frozen=True)
class SourceSnapshot:
    path: str
    content: str
    content_sha256: str
    blob_sha: str | None
    requested_ref: str
    status: str
    verified_commit_provenance: bool
    blob_identity_status: str
    computed_blob_sha: str | None
    local_sha256: str


@dataclass(frozen=True)
class ContextItem:
    kind: str
    path: str | None
    content: str
    start_line: int | None = None
    end_line: int | None = None
    truncated: bool = False


@dataclass(frozen=True)
class ReviewSnapshot:
    identity: SnapshotIdentity
    sources: tuple[SourceSnapshot, ...]
    changed_paths: tuple[str, ...]
    diff_status: str
    incomplete_paths: tuple[str, ...] = ()

    def source(self, path: str) -> SourceSnapshot:
        matches = [item for item in self.sources if item.path == path]
        if len(matches) != 1:
            raise KeyError(path)
        return matches[0]


@dataclass(frozen=True)
class ReviewContext:
    snapshot_id: str
    items: tuple[ContextItem, ...]
    static_evidence: tuple[Mapping[str, Any], ...] = ()
    metadata: Mapping[str, str] = field(default_factory=dict)
    truncated: bool = False


@dataclass(frozen=True)
class ReviewRequest:
    reviewer: ReviewerIdentity
    snapshot: ReviewSnapshot
    context: ReviewContext
    system_instruction: str


@dataclass(frozen=True)
class Finding:
    finding_id: str
    title: str
    description: str
    category: str
    severity: Severity
    confidence: Confidence
    file_path: str
    start_line: int
    end_line: int
    rationale: str
    evidence: str | None = None
    failure_scenario: str | None = None
    suggested_remediation: str | None = None
    analyzer_references: tuple[str, ...] = ()

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any]) -> "Finding":
        if not isinstance(payload, Mapping):
            raise ValueError("finding must be an object")
        allowed = {"finding_id", "title", "description", "category", "severity", "confidence", "file_path", "start_line", "end_line", "rationale", "evidence", "failure_scenario", "suggested_remediation", "analyzer_references"}
        _strict_mapping(payload, allowed)
        refs = payload.get("analyzer_references", [])
        if not isinstance(refs, list) or len(refs) > 20 or any(not isinstance(item, str) or len(item) > 200 for item in refs):
            raise ValueError("invalid analyzer_references")
        start_line = _line(payload.get("start_line"), "start_line")
        end_line = _line(payload.get("end_line"), "end_line")
        if end_line < start_line:
            raise ValueError("invalid line range")
        return cls(
            _text(payload.get("finding_id"), "finding_id", limit=200),
            _text(payload.get("title"), "title", limit=500),
            _text(payload.get("description"), "description"),
            _text(payload.get("category"), "category", limit=80),
            Severity(payload.get("severity")),
            Confidence(payload.get("confidence")),
            _path(payload.get("file_path")),
            start_line,
            end_line,
            _text(payload.get("rationale"), "rationale"),
            _text(payload.get("evidence"), "evidence", optional=True, limit=MAX_EVIDENCE_CHARS),
            _text(payload.get("failure_scenario"), "failure_scenario", optional=True),
            _text(payload.get("suggested_remediation"), "suggested_remediation", optional=True),
            tuple(refs),
        )


@dataclass(frozen=True)
class ReviewResponse:
    schema_version: str
    reviewer: ReviewerIdentity
    status: ReviewStatus
    findings: tuple[Finding, ...]
    abstention_reason: str | None = None

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any]) -> "ReviewResponse":
        if not isinstance(payload, Mapping):
            raise ValueError("review response must be an object")
        allowed = {"schema_version", "reviewer", "status", "findings", "abstention_reason"}
        _strict_mapping(payload, allowed)
        findings = payload.get("findings")
        if not isinstance(findings, list) or len(findings) > MAX_FINDINGS:
            raise ValueError("invalid findings")
        finding_ids = [item.get("finding_id") for item in findings if isinstance(item, Mapping)]
        if len(finding_ids) != len(set(finding_ids)):
            raise ValueError("duplicate finding_id")
        status = ReviewStatus(payload.get("status"))
        reason = _text(payload.get("abstention_reason"), "abstention_reason", optional=True)
        if status == ReviewStatus.ABSTAINED and reason is None:
            raise ValueError("abstention_reason is required for abstention")
        if status == ReviewStatus.COMPLETED and reason is not None:
            raise ValueError("abstention_reason is not valid for completed review")
        return cls(_text(payload.get("schema_version"), "schema_version", limit=20), ReviewerIdentity(payload.get("reviewer")), status, tuple(Finding.from_mapping(item) for item in findings), reason)


@dataclass(frozen=True)
class FindingVerification:
    finding: Finding
    status: VerificationStatus
    snapshot_identity_matches: bool
    location_valid: bool
    evidence_matches: bool | None
    reasons: tuple[str, ...]
    fingerprint: str


@dataclass(frozen=True)
class AggregatedReview:
    snapshot_id: str
    status: str
    findings: tuple[FindingVerification, ...]
    rejected: tuple[FindingVerification, ...]
    reviewer_statuses: Mapping[str, str]
    overlaps: tuple[tuple[str, ...], ...] = ()
    conflicts: tuple[str, ...] = ()


class ReviewFoundationError(Exception):
    """Controlled foundation error; never contains provider secrets."""
