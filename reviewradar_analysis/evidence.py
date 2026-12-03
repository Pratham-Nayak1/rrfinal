"""Analyzer-independent evidence normalization and aggregation."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re
from typing import Any, Iterable

from .bandit import BANDIT_VERSION, BanditFinding, BanditReview
from .ruff import RuffFinding, RuffReview

RUFF_VERSION = "0.8.6"
MAX_EVIDENCE_CHARS = 400
MAX_MESSAGE_CHARS = 1_000
MAX_PATCH_DISPLAY_CHARS = 20_000
MAX_METADATA_CHARS = 240
MAX_BODY_DISPLAY_CHARS = 6_000

_SECRET_PATTERNS = (
    (re.compile(r"(?i)\b(?:gh[pousr]|github_pat)_[A-Za-z0-9_]{20,}"), "<REDACTED_GITHUB_TOKEN>"),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{20,}"), "Bearer <REDACTED>"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "<REDACTED_AWS_ACCESS_KEY>"),
    (re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|$)", re.DOTALL), "<REDACTED_PRIVATE_KEY>"),
    (re.compile(r"(?im)(?<![?&])(?P<name>\b(?:api[_-]?(?:key|secret)|aws[_-]?secret[_-]?access[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret|password|private[_-]?key|secret|token)\b)(?P<separator>\s*[:=]\s*)(?:(?P<quote>['\"])(?P<quoted>[^\r\n]*?)(?P=quote)|(?P<bare>[^\s,;#)\]}]+))"), None),
)


@dataclass(frozen=True)
class EvidenceContext:
    repository_owner: str | None = None
    repository_name: str | None = None
    pull_request_number: int | None = None
    requested_ref: str | None = None
    blob_sha: str | None = None
    source_status: str = "unknown"
    verified_commit_provenance: bool = False


@dataclass(frozen=True)
class UnifiedEvidence:
    fingerprint: str
    analyzer: str
    analyzer_version: str
    rule_id: str
    rule_name: str
    message: str
    severity: str | None
    confidence: str | None
    category: str | None
    repository_owner: str | None
    repository_name: str | None
    pull_request_number: int | None
    requested_ref: str | None
    file_path: str
    blob_sha: str | None
    source_status: str
    verified_commit_provenance: bool
    start_line: int | None
    end_line: int | None
    start_column: int | None
    end_column: int | None
    changed_line_status: str
    evidence: str | None
    original: RuffFinding | BanditFinding


@dataclass(frozen=True)
class AnalyzerEvidenceSummary:
    analyzer: str
    status: str
    finding_count: int
    eligible_files: int | None = None
    attempted_files: int | None = None
    analyzed_files: int | None = None
    failed_files: int | None = None
    skipped_files: int | None = None
    truncated: bool = False


@dataclass(frozen=True)
class UnifiedReview:
    repository_owner: str
    repository_name: str
    pull_request_number: int
    requested_ref: str
    ruff: RuffReview
    bandit: BanditReview
    findings: tuple[UnifiedEvidence, ...]
    status: str
    summaries: tuple[AnalyzerEvidenceSummary, ...]


def _identity_value(value: Any, field: str, *, required: bool = False) -> str | int | None:
    if value is None:
        if required:
            raise ValueError(f"Evidence identity field is missing: {field}")
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int)) or (isinstance(value, str) and not value):
        raise ValueError(f"Evidence identity field is invalid: {field}")
    if isinstance(value, int) and value <= 0:
        raise ValueError(f"Evidence identity field is invalid: {field}")
    return value


def _fingerprint(
    analyzer: str,
    analyzer_version: str,
    context: EvidenceContext,
    rule_id: str,
    path: str,
    start_line: int | None,
    start_column: int | None,
    end_line: int | None,
    end_column: int | None,
    message: str,
) -> str:
    payload = {
        "analyzer": _identity_value(analyzer, "analyzer", required=True),
        "analyzer_version": _identity_value(analyzer_version, "analyzer_version", required=True),
        "repository_owner": _identity_value(context.repository_owner, "repository_owner"),
        "repository_name": _identity_value(context.repository_name, "repository_name"),
        "pull_request_number": _identity_value(context.pull_request_number, "pull_request_number"),
        "requested_ref": _identity_value(context.requested_ref, "requested_ref"),
        "blob_sha": _identity_value(context.blob_sha, "blob_sha"),
        "rule_id": _identity_value(rule_id, "rule_id", required=True),
        "file_path": _identity_value(path, "file_path", required=True),
        "start_line": start_line,
        "start_column": start_column,
        "end_line": end_line,
        "end_column": end_column,
        "message": message,
    }
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _bounded_message(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("Evidence message must be a non-empty string")
    return value[:MAX_MESSAGE_CHARS]


def _bounded_excerpt(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Evidence excerpt must be a string or None")
    return sanitize_display_text(value, MAX_EVIDENCE_CHARS)


def _redact_text(value: str) -> str:
    redacted = value
    for pattern, replacement in _SECRET_PATTERNS:
        if replacement is not None:
            redacted = pattern.sub(replacement, redacted)
        else:
            def replace_assignment(match: re.Match[str]) -> str:
                return f"{match.group('name')}{match.group('separator')}{match.group('quote') or ''}<REDACTED_SECRET>{match.group('quote') or ''}"

            redacted = pattern.sub(replace_assignment, redacted)
    return redacted


def sanitize_display_text(value: Any, max_chars: int = MAX_EVIDENCE_CHARS) -> str | None:
    """Return bounded, redacted display text, or None when no safe text exists."""
    text, _ = sanitize_display_value(value, max_chars)
    return text


def sanitize_display_value(value: Any, max_chars: int, fallback: str = "Unavailable") -> tuple[str, bool]:
    """Return safe bounded display text and whether the source was truncated."""
    if not isinstance(value, str):
        return fallback, False
    redacted = _redact_text(value)
    return redacted[:max_chars], len(redacted) > max_chars


def sanitize_display_patch(value: Any, max_chars: int = MAX_PATCH_DISPLAY_CHARS) -> tuple[str, bool]:
    """Return a bounded patch display copy and whether it was truncated."""
    return sanitize_display_value(value, max_chars, "Patch unavailable for safe display.")


def _category(analyzer: str, rule_id: str) -> str:
    if analyzer == "bandit":
        return "security"
    if rule_id.startswith(("F", "E9")):
        return "correctness"
    if rule_id.startswith(("I", "UP", "SIM")):
        return "maintainability"
    return "style"


def normalize_ruff_finding(finding: RuffFinding, context: EvidenceContext, source_status: str | None = None) -> UnifiedEvidence:
    if not all(isinstance(value, str) and value for value in (finding.rule, finding.path, finding.message or finding.description)):
        raise ValueError("Ruff finding is missing required evidence fields")
    if finding.changed_line_status not in {"changed", "unchanged", "unknown"}:
        raise ValueError("Ruff finding has invalid attribution")
    raw_message = finding.message or finding.description
    message = _bounded_message(raw_message)
    analyzer_version = RUFF_VERSION
    status = source_status or context.source_status
    return UnifiedEvidence(
        fingerprint=_fingerprint("ruff", analyzer_version, context, finding.rule, finding.path, finding.start_line, finding.start_column, finding.end_line, finding.end_column, raw_message),
        analyzer="ruff",
        analyzer_version=analyzer_version,
        rule_id=finding.rule,
        rule_name=finding.description,
        message=message,
        severity=finding.severity,
        confidence=None,
        category=_category("ruff", finding.rule),
        repository_owner=context.repository_owner,
        repository_name=context.repository_name,
        pull_request_number=context.pull_request_number,
        requested_ref=context.requested_ref,
        file_path=finding.path,
        blob_sha=context.blob_sha,
        source_status=status,
        verified_commit_provenance=context.verified_commit_provenance,
        start_line=finding.start_line,
        end_line=finding.end_line,
        start_column=finding.start_column,
        end_column=finding.end_column,
        changed_line_status=finding.changed_line_status,
        evidence=_bounded_excerpt(finding.evidence),
        original=finding,
    )


def normalize_bandit_finding(finding: BanditFinding, context: EvidenceContext, source_status: str | None = None) -> UnifiedEvidence:
    if not all(isinstance(value, str) and value for value in (finding.test_id, finding.test_name, finding.message, finding.path, finding.version)):
        raise ValueError("Bandit finding is missing required evidence fields")
    if finding.changed_line_status not in {"changed", "unchanged", "unknown"}:
        raise ValueError("Bandit finding has invalid attribution")
    raw_message = finding.message
    message = _bounded_message(raw_message)
    analyzer_version = finding.version or BANDIT_VERSION
    status = source_status or context.source_status
    return UnifiedEvidence(
        fingerprint=_fingerprint("bandit", analyzer_version, context, finding.test_id, finding.path, finding.start_line, finding.start_column, finding.end_line, finding.end_column, raw_message),
        analyzer="bandit",
        analyzer_version=analyzer_version,
        rule_id=finding.test_id,
        rule_name=finding.test_name,
        message=message,
        severity=finding.severity,
        confidence=finding.confidence,
        category="security",
        repository_owner=context.repository_owner,
        repository_name=context.repository_name,
        pull_request_number=context.pull_request_number,
        requested_ref=context.requested_ref,
        file_path=finding.path,
        blob_sha=context.blob_sha,
        source_status=status,
        verified_commit_provenance=context.verified_commit_provenance,
        start_line=finding.start_line,
        end_line=finding.end_line,
        start_column=finding.start_column,
        end_column=finding.end_column,
        changed_line_status=finding.changed_line_status,
        evidence=_bounded_excerpt(finding.evidence),
        original=finding,
    )


def _deduplicate_same_analyzer(findings: Iterable[UnifiedEvidence]) -> tuple[UnifiedEvidence, ...]:
    seen: set[tuple[str, str]] = set()
    result: list[UnifiedEvidence] = []
    for finding in findings:
        key = (finding.analyzer, finding.fingerprint)
        if key not in seen:
            seen.add(key)
            result.append(finding)
    return tuple(result)


def _source_status(review: RuffReview | BanditReview, path: str) -> str:
    for result in review.files:
        if result.path == path:
            return "complete" if result.status == "completed" else result.status
    return "unknown"


def _summary(name: str, review: RuffReview | BanditReview, findings: tuple[UnifiedEvidence, ...]) -> AnalyzerEvidenceSummary:
    if isinstance(review, BanditReview):
        return AnalyzerEvidenceSummary(name, review.status, len(findings), review.eligible_files, review.attempted_files, review.analyzed_files, review.failed_files, review.skipped_files, review.truncated)
    return AnalyzerEvidenceSummary(name, review.status, len(findings))


def _overall_status(ruff: RuffReview, bandit: BanditReview) -> str:
    statuses = (ruff.status, bandit.status)
    if statuses == ("completed", "completed"):
        return "completed"
    if any(status == "failed" for status in statuses):
        return "failed"
    if any("unavailable" in status or status == "no_supported_python" for status in statuses):
        return "unavailable"
    if any(status == "partial" for status in statuses):
        return "partial"
    return "failed"


def build_unified_review(detail: Any, ruff: RuffReview, bandit: BanditReview) -> UnifiedReview:
    pr = detail.pull_request
    context = EvidenceContext(pr.owner, pr.repository, pr.number, pr.head_sha)
    normalized: list[UnifiedEvidence] = []
    for finding in ruff.findings:
        normalized.append(normalize_ruff_finding(finding, context, _source_status(ruff, finding.path)))
    for finding in bandit.findings:
        normalized.append(normalize_bandit_finding(finding, context, _source_status(bandit, finding.path)))
    ruff_evidence = tuple(item for item in normalized if item.analyzer == "ruff")
    bandit_evidence = tuple(item for item in normalized if item.analyzer == "bandit")
    findings = _deduplicate_same_analyzer(ruff_evidence) + _deduplicate_same_analyzer(bandit_evidence)
    return UnifiedReview(pr.owner, pr.repository, pr.number, pr.head_sha, ruff, bandit, findings, _overall_status(ruff, bandit), (_summary("ruff", ruff, ruff_evidence), _summary("bandit", bandit, bandit_evidence)))
