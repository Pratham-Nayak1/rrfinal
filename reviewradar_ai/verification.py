"""Deterministic finding verification against an immutable snapshot."""

from __future__ import annotations

import hashlib
import re

from .contracts import Finding, FindingVerification, ReviewResponse, ReviewSnapshot, VerificationStatus


def _fingerprint(finding: Finding, snapshot: ReviewSnapshot) -> str:
    value = "|".join((snapshot.identity.snapshot_id, finding.file_path, str(finding.start_line), str(finding.end_line), finding.category, finding.title, finding.description))
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _normalize(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip())


def verify_finding(finding: Finding, snapshot: ReviewSnapshot) -> FindingVerification:
    reasons: list[str] = []
    try:
        source = snapshot.source(finding.file_path)
    except KeyError:
        return FindingVerification(finding, VerificationStatus.REJECTED, True, False, False, ("file_not_in_snapshot",), _fingerprint(finding, snapshot))
    lines = source.content.splitlines()
    location_valid = 1 <= finding.start_line <= finding.end_line <= len(lines)
    if not location_valid:
        reasons.append("line_range_invalid")
    evidence_matches: bool | None = None
    if finding.evidence is None:
        reasons.append("evidence_missing")
    else:
        expected = "\n".join(lines[finding.start_line - 1 : finding.end_line]) if location_valid else ""
        evidence_matches = _normalize(finding.evidence) in _normalize(expected) if expected else False
        if not evidence_matches:
            reasons.append("evidence_mismatch")
    if not location_valid:
        status = VerificationStatus.REJECTED
    elif evidence_matches is True:
        status = VerificationStatus.VERIFIED
    elif evidence_matches is False:
        status = VerificationStatus.UNVERIFIED
    else:
        status = VerificationStatus.PARTIALLY_VERIFIED
    if not reasons:
        reasons.append("source_location_and_evidence_match")
    return FindingVerification(finding, status, True, location_valid, evidence_matches, tuple(reasons), _fingerprint(finding, snapshot))


def verify_response(response: ReviewResponse, snapshot: ReviewSnapshot) -> tuple[FindingVerification, ...]:
    return tuple(verify_finding(finding, snapshot) for finding in response.findings)
