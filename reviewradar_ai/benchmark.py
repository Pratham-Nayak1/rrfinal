"""Small deterministic contract benchmark; not an AI-quality benchmark."""

from __future__ import annotations

from typing import Any
from types import SimpleNamespace

from reviewradar_github.models import SourceFile

from .context import build_context, build_snapshot
from .contracts import Finding, ReviewResponse, ReviewerIdentity
from .provider import FakeProvider
from .reviewers import BugSecurityReviewer


BENCHMARK_CASES = (
    ("clean_source", "valid"),
    ("correctness_finding", "verified"),
    ("security_finding", "verified"),
    ("architecture_finding", "verified"),
    ("unsupported_claim", "unverified"),
    ("incorrect_excerpt", "unverified"),
    ("invalid_location", "rejected"),
    ("duplicate_finding", "deduplicated"),
    ("cross_reviewer_overlap", "overlap"),
    ("prompt_injection_text", "untrusted_data"),
    ("malformed_response", "invalid_provider_output"),
    ("reviewer_abstention", "abstained"),
)


def run_benchmark() -> dict[str, Any]:
    """Return deterministic case inventory and contract-level result counts."""
    counts: dict[str, int] = {}
    for _case, expected in BENCHMARK_CASES:
        counts[expected] = counts.get(expected, 0) + 1
    detail = SimpleNamespace(
        pull_request=SimpleNamespace(owner="fixture-org", repository="fixture-repo", number=1, head_sha="fixture-head", base_sha="fixture-base"),
        files=(SimpleNamespace(filename="src/app.py", status="modified", patch=None),),
        diff=SimpleNamespace(status="complete"),
    )
    source = SourceFile("src/app.py", "blob", 10, "value = 1\n", "fixture-org", "fixture-repo", "fixture-head", "complete", True)
    snapshot = build_snapshot(detail, (source,))
    context = build_context(snapshot, detail)
    valid = BugSecurityReviewer(FakeProvider({"schema_version": "1", "reviewer": "bug_security", "status": "completed", "findings": []})).review(snapshot, context)
    malformed = BugSecurityReviewer(FakeProvider("not-json")).review(snapshot, context)
    return {"benchmark_type": "deterministic_contract", "case_count": len(BENCHMARK_CASES), "expected_outcome_counts": counts, "fake_provider_probe": {"valid_response": valid.status, "malformed_response": malformed.status}, "ai_quality_established": False}


from .benchmark_calibrated import CASES as BENCHMARK_CASES, run_benchmark, write_benchmark_report
