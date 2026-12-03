from types import SimpleNamespace

import pytest

from reviewradar_analysis.bandit import BanditFileResult, BanditFinding, BanditReview
from reviewradar_analysis.evidence import EvidenceContext, build_unified_review, normalize_bandit_finding, normalize_ruff_finding, sanitize_display_patch, sanitize_display_text
from reviewradar_analysis.ruff import RuffFileResult, RuffFinding, RuffReview


def _ruff(rule="F821", path="src/app.py", message="undefined name", attribution="changed", evidence="return missing"):
    return RuffFinding("ruff", rule, message, "high", path, 3, 1, 3, 8, message, evidence, attribution)


def _bandit(test_id="B301", path="src/app.py", attribution="changed", version="1.9.2", message="unsafe call", evidence="pickle.loads(data)"):
    return BanditFinding("bandit", version, test_id, "blacklist", message, "MEDIUM", "HIGH", path, 3, 3, 1, 8, evidence, attribution)


def test_normalizers_preserve_identity_provenance_and_original_records():
    context = EvidenceContext("org", "repo", 7, "head-sha", "blob-sha", "complete", False)
    ruff = normalize_ruff_finding(_ruff(), context)
    bandit = normalize_bandit_finding(_bandit(), context)
    assert (ruff.analyzer, ruff.rule_id, ruff.confidence, ruff.requested_ref, ruff.blob_sha, ruff.original.rule) == ("ruff", "F821", None, "head-sha", "blob-sha", "F821")
    assert (bandit.analyzer, bandit.rule_id, bandit.severity, bandit.confidence, bandit.verified_commit_provenance, bandit.original.test_id) == ("bandit", "B301", "MEDIUM", "HIGH", False, "B301")


def test_fingerprints_are_deterministic_and_same_analyzer_duplicates_collapse():
    context = EvidenceContext("org", "repo", 7, "head-sha")
    first = normalize_ruff_finding(_ruff(), context)
    second = normalize_ruff_finding(_ruff(), context)
    review = build_unified_review(SimpleNamespace(pull_request=SimpleNamespace(owner="org", repository="repo", number=7, head_sha="head-sha")), RuffReview("completed", (first.original, first.original), (RuffFileResult("src/app.py", "completed", (first.original, first.original)),)), BanditReview("completed"))
    assert first.fingerprint == second.fingerprint
    assert len(review.findings) == 1


@pytest.mark.parametrize(
    "context_a,context_b",
    [
        (EvidenceContext("org", "repo", 7, "head"), EvidenceContext("other", "repo", 7, "head")),
        (EvidenceContext("org", "repo", 7, "head"), EvidenceContext("org", "other", 7, "head")),
        (EvidenceContext("org", "repo", 7, "head"), EvidenceContext("org", "repo", 8, "head")),
        (EvidenceContext("org", "repo", 7, "head"), EvidenceContext("org", "repo", 7, "other-head")),
        (EvidenceContext("org", "repo", 7, "head", "blob"), EvidenceContext("org", "repo", 7, "head", "other-blob")),
    ],
)
def test_fingerprints_separate_source_contexts(context_a, context_b):
    assert normalize_ruff_finding(_ruff(), context_a).fingerprint != normalize_ruff_finding(_ruff(), context_b).fingerprint


def test_fingerprint_includes_analyzer_version_and_stays_deterministic_without_blob_sha():
    context = EvidenceContext("org", "repo", 7, "head")
    first = normalize_bandit_finding(_bandit(version="1.9.2"), context)
    second = normalize_bandit_finding(_bandit(version="1.9.2"), context)
    newer = normalize_bandit_finding(_bandit(version="1.9.3"), context)
    assert first.blob_sha is None
    assert first.fingerprint == second.fingerprint
    assert first.fingerprint != newer.fingerprint


def test_fingerprint_changes_for_rule_path_line_and_message():
    context = EvidenceContext("org", "repo", 7, "head")
    base = normalize_ruff_finding(_ruff(), context)
    assert base.fingerprint != normalize_ruff_finding(_ruff(rule="F401"), context).fingerprint
    assert base.fingerprint != normalize_ruff_finding(_ruff(path="other.py"), context).fingerprint
    assert base.fingerprint != normalize_ruff_finding(_ruff(message="different"), context).fingerprint
    assert base.fingerprint != normalize_ruff_finding(RuffFinding("ruff", "F821", "undefined", "high", "src/app.py", 4, 1, 4, 8, "undefined", "return missing", "changed"), context).fingerprint


def test_fingerprint_changes_for_columns_and_missing_columns_are_deterministic():
    context = EvidenceContext("org", "repo", 7, "head")
    base = normalize_ruff_finding(_ruff(), context)
    start_column = normalize_ruff_finding(RuffFinding("ruff", "F821", "undefined", "high", "src/app.py", 3, 2, 3, 8, "undefined name", "return missing", "changed"), context)
    end_column = normalize_ruff_finding(RuffFinding("ruff", "F821", "undefined", "high", "src/app.py", 3, 1, 3, 9, "undefined name", "return missing", "changed"), context)
    both_columns = normalize_ruff_finding(RuffFinding("ruff", "F821", "undefined", "high", "src/app.py", 3, 2, 3, 9, "undefined name", "return missing", "changed"), context)
    missing_one = normalize_ruff_finding(RuffFinding("ruff", "undefined", "undefined", "high", "src/app.py", 3, None, 3, None, "undefined", "return missing", "changed"), context)
    missing_two = normalize_ruff_finding(RuffFinding("ruff", "undefined", "undefined", "high", "src/app.py", 3, None, 3, None, "undefined", "return missing", "changed"), context)
    assert len({base.fingerprint, start_column.fingerprint, end_column.fingerprint, both_columns.fingerprint}) == 4
    assert missing_one.fingerprint == missing_two.fingerprint


def test_same_columns_still_deduplicate():
    context = EvidenceContext("org", "repo", 7, "head")
    first = normalize_ruff_finding(_ruff(), context)
    second = normalize_ruff_finding(_ruff(), context)
    assert first.fingerprint == second.fingerprint


def test_ruff_and_bandit_findings_remain_separate():
    detail = SimpleNamespace(pull_request=SimpleNamespace(owner="org", repository="repo", number=7, head_sha="head-sha"))
    ruff_finding = _ruff()
    bandit_finding = _bandit()
    review = build_unified_review(detail, RuffReview("completed", (ruff_finding,), (RuffFileResult("src/app.py", "completed", (ruff_finding,)),)), BanditReview("completed", (bandit_finding,), (BanditFileResult("src/app.py", "completed", (bandit_finding,)),)))
    assert {item.analyzer for item in review.findings} == {"ruff", "bandit"}
    assert review.status == "completed"


@pytest.mark.parametrize("status,expected", [("completed", "completed"), ("partial", "partial"), ("bandit_unavailable", "unavailable"), ("failed", "failed")])
def test_overall_status_preserves_analyzer_failure_semantics(status, expected):
    detail = SimpleNamespace(pull_request=SimpleNamespace(owner="org", repository="repo", number=7, head_sha="head-sha"))
    review = build_unified_review(detail, RuffReview("completed"), BanditReview(status))
    assert review.status == expected


def test_partial_results_preserve_findings_and_bandit_coverage():
    detail = SimpleNamespace(pull_request=SimpleNamespace(owner="org", repository="repo", number=7, head_sha="head-sha"))
    finding = _bandit()
    bandit = BanditReview("partial", (finding,), (BanditFileResult("src/app.py", "completed", (finding,)), BanditFileResult("other.py", "source_not_found")), 2, 2, 1, 1, 0, (), False)
    review = build_unified_review(detail, RuffReview("completed"), bandit)
    assert review.status == "partial"
    assert len(review.findings) == 1
    assert review.summaries[1].analyzed_files == 1
    assert review.summaries[1].failed_files == 1


def test_malformed_required_finding_fields_are_rejected():
    context = EvidenceContext("org", "repo", 7, "head-sha")
    with pytest.raises(ValueError):
        normalize_ruff_finding(_ruff(rule="", message=""), context)
    with pytest.raises(ValueError):
        normalize_bandit_finding(_bandit(test_id=""), context)


def test_normalized_messages_and_excerpts_are_bounded():
    context = EvidenceContext("org", "repo", 7, "head")
    ruff = normalize_ruff_finding(_ruff(message="m" * 2_000), context)
    bandit = normalize_bandit_finding(_bandit(message="m" * 2_000, evidence="e" * 2_000), context)
    assert len(ruff.message) == 1_000
    assert len(bandit.message) == 1_000
    assert len(bandit.evidence) == 400


def test_long_messages_are_bounded_without_being_truncated_for_identity():
    context = EvidenceContext("org", "repo", 7, "head")
    first = normalize_ruff_finding(_ruff(message="m" * 1_000 + "a"), context)
    second = normalize_ruff_finding(_ruff(message="m" * 1_000 + "b"), context)
    assert len(first.message) == 1_000
    assert first.fingerprint != second.fingerprint


def test_non_string_excerpts_are_rejected_without_changing_original():
    context = EvidenceContext("org", "repo", 7, "head")
    finding = _bandit(evidence=object())
    with pytest.raises(ValueError):
        normalize_bandit_finding(finding, context)
    assert finding.evidence.__class__ is object


def test_obvious_secrets_are_redacted_from_normalized_excerpt_only():
    context = EvidenceContext("org", "repo", 7, "head")
    excerpt = "token = ghp_abcdefghijklmnopqrstuvwxyz1234567890; password='super-secret-value' AKIA1234567890ABCDEF Bearer abcdefghijklmnopqrstuvwxyz123456"
    finding = _ruff(evidence=excerpt)
    normalized = normalize_ruff_finding(finding, context)
    assert "ghp_" not in normalized.evidence
    assert "super-secret-value" not in normalized.evidence
    assert "AKIA1234567890ABCDEF" not in normalized.evidence
    assert "Bearer abcdefghijklmnopqrstuvwxyz123456" not in normalized.evidence
    assert finding.evidence == excerpt


@pytest.mark.parametrize(
    "excerpt",
    [
        "api_secret=supersecretvalue",
        "API_SECRET = supersecretvalue",
        "AWS_SECRET_ACCESS_KEY = supersecretvalue",
        "password = 'secret value with spaces'",
        'client_secret = "another secret value"',
        "access_token = abc123",
    ],
)
def test_secret_assignments_are_redacted_without_cross_line_consumption(excerpt):
    redacted = sanitize_display_text(excerpt)
    assert redacted is not None
    assert "supersecretvalue" not in redacted
    assert "secret value with spaces" not in redacted
    assert "another secret value" not in redacted
    assert "abc123" not in redacted


def test_redaction_preserves_benign_urls_and_identifiers():
    assert sanitize_display_text("https://example.test/a?token=abc") == "https://example.test/a?token=abc"
    assert sanitize_display_text("token_count = 3") == "token_count = 3"
    assert sanitize_display_text("https://example.test/a?key=abc&password=ok") == "https://example.test/a?key=abc&password=ok"


def test_patch_display_is_bounded_redacted_and_does_not_mutate_source():
    patch = "@@ -1 +1 @@\n+API_SECRET = supersecretvalue\n" + ("+safe\n" * 10_000)
    display, truncated = sanitize_display_patch(patch)
    assert "supersecretvalue" not in display
    assert len(display) == 20_000
    assert truncated is True
    assert "supersecretvalue" in patch


def test_patch_display_failure_is_safe():
    display, truncated = sanitize_display_patch(object())
    assert display == "Patch unavailable for safe display."
    assert truncated is False


def test_non_secret_source_text_is_preserved():
    context = EvidenceContext("org", "repo", 7, "head")
    finding = _ruff(evidence="token_count = 3; password_policy = 'longer passwords required'")
    normalized = normalize_ruff_finding(finding, context)
    assert normalized.evidence == finding.evidence
