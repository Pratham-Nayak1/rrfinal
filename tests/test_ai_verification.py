from types import SimpleNamespace

from reviewradar_ai.aggregation import aggregate_reviews
from reviewradar_ai.context import build_context, build_snapshot
from reviewradar_ai.contracts import Finding, ReviewResponse, ReviewerIdentity, VerificationStatus
from reviewradar_ai.verification import verify_response
from tests.test_ai_context import _detail, _source


def _snapshot():
    detail = _detail()
    return build_snapshot(detail, (_source(content="value = 1\n"),))


def _finding(**kwargs):
    value = {"finding_id": "f", "title": "Issue", "description": "Concrete issue", "category": "logic", "severity": "medium", "confidence": "high", "file_path": "src/app.py", "start_line": 1, "end_line": 1, "rationale": "The line is unsafe", "evidence": "value = 1"}
    value.update(kwargs)
    return Finding.from_mapping(value)


def test_matching_source_evidence_is_verified():
    result = verify_response(ReviewResponse("1", ReviewerIdentity.BUG_SECURITY, "completed", (_finding(),)), _snapshot())
    assert result[0].status is VerificationStatus.VERIFIED
    assert result[0].snapshot_identity_matches
    assert result[0].evidence_matches is True


def test_bad_location_is_rejected_and_bad_excerpt_is_unverified():
    snapshot = _snapshot()
    invalid = verify_response(ReviewResponse("1", ReviewerIdentity.BUG_SECURITY, "completed", (_finding(start_line=2, end_line=2),)), snapshot)
    mismatch = verify_response(ReviewResponse("1", ReviewerIdentity.BUG_SECURITY, "completed", (_finding(evidence="not source"),)), snapshot)
    assert invalid[0].status is VerificationStatus.REJECTED
    assert mismatch[0].status is VerificationStatus.UNVERIFIED


def test_duplicate_and_cross_reviewer_overlap_are_explicit():
    snapshot = _snapshot()
    first = verify_response(ReviewResponse("1", ReviewerIdentity.BUG_SECURITY, "completed", (_finding(),)), snapshot)[0]
    second = verify_response(ReviewResponse("1", ReviewerIdentity.ARCHITECTURE_MAINTAINABILITY, "completed", (_finding(finding_id="other"),)), snapshot)[0]
    aggregated = aggregate_reviews(snapshot, {"bug_security": ("completed", (first,)), "architecture_maintainability": ("completed", (second,))})
    assert aggregated.status == "completed"
    assert len(aggregated.findings) == 1
    assert aggregated.overlaps == (("architecture_maintainability", "bug_security"),)


def test_conflicting_severity_is_reported_without_upgrade():
    snapshot = _snapshot()
    first = verify_response(ReviewResponse("1", ReviewerIdentity.BUG_SECURITY, "completed", (_finding(),)), snapshot)[0]
    second = verify_response(ReviewResponse("1", ReviewerIdentity.ARCHITECTURE_MAINTAINABILITY, "completed", (_finding(finding_id="other", severity="high"),)), snapshot)[0]
    aggregated = aggregate_reviews(snapshot, {"bug_security": ("completed", (first,)), "architecture_maintainability": ("completed", (second,))})
    assert len(aggregated.conflicts) == 1
    assert aggregated.findings[0].finding.severity.value == "medium"


def test_both_reviewers_abstaining_is_not_clean():
    snapshot = _snapshot()
    aggregated = aggregate_reviews(snapshot, {"bug_security": ("abstained", ()), "architecture_maintainability": ("abstained", ())})
    assert aggregated.status == "abstained"


def test_rejected_findings_do_not_make_review_clean():
    snapshot = _snapshot()
    rejected = verify_response(ReviewResponse("1", ReviewerIdentity.BUG_SECURITY, "completed", (_finding(start_line=4, end_line=4),)), snapshot)[0]
    aggregated = aggregate_reviews(snapshot, {"bug_security": ("completed", (rejected,))})
    assert aggregated.status == "partial"
    assert len(aggregated.rejected) == 1
