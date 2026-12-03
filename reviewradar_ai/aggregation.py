"""Conservative post-verification aggregation."""

from __future__ import annotations

from collections import defaultdict

from .contracts import AggregatedReview, FindingVerification, ReviewSnapshot, VerificationStatus


def aggregate_reviews(snapshot: ReviewSnapshot, runs: dict[str, tuple[str, tuple[FindingVerification, ...]]]) -> AggregatedReview:
    accepted: list[FindingVerification] = []
    rejected: list[FindingVerification] = []
    reviewer_statuses = {name: status for name, (status, _items) in runs.items()}
    seen: set[str] = set()
    overlap_map: dict[tuple[str, int, int], list[str]] = defaultdict(list)
    assessments: dict[str, list[FindingVerification]] = defaultdict(list)
    for reviewer, (_status, items) in runs.items():
        for item in items:
            assessments[item.fingerprint].append(item)
            if item.status == VerificationStatus.REJECTED:
                rejected.append(item)
            elif item.fingerprint not in seen:
                seen.add(item.fingerprint)
                accepted.append(item)
            overlap_map[(item.finding.file_path, item.finding.start_line, item.finding.end_line)].append(reviewer)
    overlaps = tuple(tuple(sorted(set(reviewers))) for reviewers in overlap_map.values() if len(set(reviewers)) > 1)
    conflicts = tuple(fingerprint for fingerprint, items in assessments.items() if len({item.finding.severity for item in items}) > 1 or len({item.finding.confidence for item in items}) > 1)
    if reviewer_statuses and all(status == "abstained" for status in reviewer_statuses.values()):
        status = "abstained"
    elif any(status not in {"completed", "abstained"} for status in reviewer_statuses.values()) or ("abstained" in reviewer_statuses.values() and len(reviewer_statuses) > 1):
        status = "partial"
    elif rejected or any(item.status != VerificationStatus.VERIFIED for item in accepted):
        status = "partial"
    else:
        status = "completed"
    return AggregatedReview(snapshot.identity.snapshot_id, status, tuple(accepted), tuple(rejected), reviewer_statuses, overlaps, conflicts)
