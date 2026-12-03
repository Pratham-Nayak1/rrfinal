from pathlib import Path

import pytest

from reviewradar_ai.campaign import import_campaign_submission
from reviewradar_ai.dry_run import run_dry_run, write_dry_run_report


def test_synthetic_dry_run_exercises_intake_without_becoming_campaign_evidence(tmp_path):
    report = run_dry_run(tmp_path / "dry-run")
    assert report["status"] == "synthetic_dry_run_only"
    assert report["synthetic_submissions"] == 60
    assert report["actual_human_submissions"] == 0
    assert report["preserved_submission_artifacts"] == 60
    assert report["submission_sha256_count"] == 60
    assert report["progress"]["independently_reviewed_by_both"] == 30
    assert report["progress"]["ready_for_comparison"] == 30
    assert report["disagreements"]["disagreements"]
    assert report["ground_truth_assessments"] == 30
    assert report["synthetic_adjudication_records"] == 1
    assert report["ai_quality_established"] is False
    assert report["campaign_state_modified"] is False


def test_synthetic_dry_run_report_is_deterministic_and_explicit(tmp_path):
    first = run_dry_run(tmp_path / "first")
    second = run_dry_run(tmp_path / "second")
    first_paths = write_dry_run_report(first, tmp_path / "report-a")
    second_paths = write_dry_run_report(second, tmp_path / "report-b")
    assert first_paths[0].read_bytes() == second_paths[0].read_bytes()
    assert first_paths[1].read_bytes() == second_paths[1].read_bytes()
    content = first_paths[1].read_text(encoding="utf-8")
    assert "not human-evaluation evidence" in content
    assert "Actual human submissions: 0" in content


def test_synthetic_artifacts_cannot_enter_real_import_path(tmp_path):
    run_dry_run(tmp_path / "dry-run")
    source = next((tmp_path / "dry-run" / "incoming" / "annotator_a").glob("*.json"))
    with pytest.raises(ValueError, match="synthetic"):
        import_campaign_submission(source, "annotator_a")


def test_dry_run_rejects_real_campaign_roots():
    for path in (Path("reports/ai_review_campaign/package"), Path("reports/ai_review_campaign/report"), Path("reports/ai_review_campaign")):
        with pytest.raises(ValueError, match="overlaps"):
            run_dry_run(path)
