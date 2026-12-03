from types import SimpleNamespace

import pytest

from reviewradar_analysis.evidence import build_unified_review
from reviewradar_analysis.ruff import RuffFileResult, RuffReview, changed_lines_from_patch
from reviewradar_analysis.bandit import BanditFileResult, BanditReview
from reviewradar_evaluation.evaluate import _match_metrics, evaluate_fixtures, write_report


def test_evaluation_fixtures_run_real_ruff_and_record_bandit_environment_state():
    report = evaluate_fixtures()
    assert report["fixture_count"] == 19
    clean = [item for item in report["results"] if item["fixture_id"].startswith("clean_")]
    assert all(item["ruff_status"] == "completed" and not item["ruff_findings"] for item in clean)
    for item in report["results"]:
        if item["analyzer"] in {"ruff", "both"}:
            assert set(item["expected_rules"]) - set(item["actual_rules"]) <= {"B105", "B324", "B301", "B602", "B101"}
    assert report["metrics"]["ruff_raw"]["recall"] == 1.0


def test_evaluation_report_is_machine_and_human_readable(tmp_path):
    paths = write_report(evaluate_fixtures(), tmp_path)
    assert all(path.exists() for path in paths)
    assert '"metrics"' in paths[0].read_text(encoding="utf-8")
    assert "## Fixture Results" in paths[1].read_text(encoding="utf-8")


def test_changed_line_attribution_matrix_is_conservative():
    assert changed_lines_from_patch("@@ -1,1 +1,2 @@\n context\n+added\n") == {2}
    assert changed_lines_from_patch(None) is None
    assert changed_lines_from_patch("not a hunk") is None
    assert changed_lines_from_patch("@@ -0,1 +1,1 @@\n-old\n+new\n") is None
    assert changed_lines_from_patch("@@ -0,0 +1,1 @@\n+added\n") == {1}
    assert changed_lines_from_patch("@@ -1,1 +0,0 @@\n-removed\n") == set()
    assert changed_lines_from_patch("@@ -1,1 +1,2 @@\n context\n+one\n@@ -8,1 +8,2 @@\n context\n+two\n") == {2, 9}


def test_unified_review_preserves_findings_when_one_analyzer_fails():
    finding = SimpleNamespace(rule="F821", path="src/app.py", start_line=2, end_line=2, start_column=1, end_column=3, message="undefined", description="undefined", severity="high", evidence=None, changed_line_status="unknown")
    detail = SimpleNamespace(pull_request=SimpleNamespace(owner="org", repository="repo", number=34, head_sha="head"))
    ruff = RuffReview("completed", (finding,), (RuffFileResult("src/app.py", "completed", (finding,)),))
    review = build_unified_review(detail, ruff, BanditReview("failed"))
    assert review.status == "failed"
    assert len(review.findings) == 1


@pytest.mark.parametrize(
    "ruff_status,bandit_status,expected",
    [("completed", "completed", "completed"), ("completed", "failed", "failed"), ("failed", "completed", "failed"), ("completed", "bandit_unavailable", "unavailable"), ("completed", "partial", "partial"), ("failed", "failed", "failed")],
)
def test_review_status_matrix(ruff_status, bandit_status, expected):
    detail = SimpleNamespace(pull_request=SimpleNamespace(owner="org", repository="repo", number=34, head_sha="head"))
    review = build_unified_review(detail, RuffReview(ruff_status), BanditReview(bandit_status))
    assert review.status == expected


def test_evaluation_bandit_coverage_invariants_are_reported():
    report = evaluate_fixtures()
    for item in report["results"]:
        coverage = item["bandit_coverage"]
        assert coverage["eligible_files"] == coverage["analyzed_files"] + coverage["failed_files"] + coverage["skipped_files"]
        assert coverage["attempted_files"] == coverage["analyzed_files"] + coverage["failed_files"]


def test_evaluation_reports_scanner_reliability_separately_from_detection_metrics():
    report = evaluate_fixtures()
    reliability = report["scanner_reliability"]["bandit"]
    assert reliability["eligible_files"] == 18
    assert reliability["successful_valid_analysis"] == 17
    assert reliability["valid_input_count"] == 17
    assert reliability["valid_input_success_rate"] == 1.0
    assert reliability["expected_invalid_rejection"] == 1
    assert reliability["expected_invalid_handled"] == 0
    assert reliability["unexpected_scanner_failure"] == 0
    assert reliability["unsupported_input"] == 1
    assert reliability["limit_skipped_input"] == 0
    assert reliability["completed_files"] == 17
    assert reliability["failed_files"] == 1
    assert reliability["timed_out_files"] == 0
    assert reliability["output_limit_files"] == 0
    assert reliability["malformed_output_files"] == 0
    assert reliability["version_mismatch_files"] == 0


def test_detection_metrics_exclude_invalid_and_unsupported_inputs():
    report = evaluate_fixtures()
    metrics = report["metrics"]["bandit_raw"]
    assert metrics["eligible_fixtures"] == 12
    assert metrics["analyzed_fixtures"] == 12
    assert metrics["excluded_by_reason"] == {"expected_invalid_input": 1, "no_ground_truth_scope": 5, "unsupported_input": 1}
    assert metrics["expected"] == 8
    assert metrics["true_positive"] == 8
    assert metrics["false_negative"] == 0
    assert metrics["unexpected_additional"] == 0
    assert metrics["expected_additional"] == 2


def test_failed_scans_cannot_become_clean_true_negatives():
    report = evaluate_fixtures()
    changed = [dict(item) for item in report["results"]]
    target = next(item for item in changed if item["fixture_id"] == "bandit_password")
    target["bandit_status"] = "failed"
    metrics = _match_metrics(changed, "bandit", "raw")
    assert metrics["excluded_by_reason"] == {"expected_invalid_input": 1, "no_ground_truth_scope": 5, "scanner_not_completed": 1, "unsupported_input": 1}
    assert metrics["expected"] == 7
    assert metrics["true_positive"] == 7
    assert metrics["false_negative"] == 0


def test_additional_diagnostics_are_explicitly_classified():
    report = evaluate_fixtures()
    subprocess = next(item for item in report["results"] if item["fixture_id"] == "bandit_subprocess")
    classifications = {item["rule_id"]: item["classification"] for item in subprocess["observed_diagnostics"]}
    assert classifications == {"B404": "expected_additional", "B607": "expected_additional", "B602": "ground_truth"}
    syntax = next(item for item in report["results"] if item["fixture_id"] == "syntax_invalid")
    assert any(item["classification"] == "duplicate_diagnostic" for item in syntax["observed_diagnostics"])


def test_unified_metrics_use_unified_records_and_zero_denominators_are_explicit():
    report = evaluate_fixtures()
    unified = report["metrics"]["unified"]
    assert unified["raw_predictions"] == 17
    assert unified["scored_predictions"] == 15
    assert unified["expected_additional"] == 2
    assert unified["false_positive"] == 0
    empty = [{"fixture_id": "clean", "analyzer": "ruff", "input_classification": "valid", "ruff_status": "completed", "bandit_status": "completed", "expected_rules": [], "expected_additional": [], "ruff_findings": [], "bandit_findings": [], "unified_findings": [], "bandit_coverage": {"skipped_files": 0, "truncated": False}}]
    metrics = _match_metrics(empty, "ruff", "raw")
    assert metrics["expected"] == 0
    assert metrics["precision"] is None
    assert metrics["recall"] is None
    assert metrics["f1"] is None

