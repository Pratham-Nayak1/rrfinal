from dataclasses import asdict
import json

import pytest

from reviewradar_ai.adjudication import AbstentionJudgment, Annotation, IndependentFinding
from reviewradar_ai.campaign import (
    CAMPAIGN_ID,
    CAMPAIGN_VERSION,
    CORPUS_VERSION,
    CampaignSubmission,
    GroundTruthAssessment,
    build_campaign_packages,
    campaign_disagreements,
    campaign_progress,
    campaign_status,
    generate_campaign_report,
    import_campaign_submission,
    write_campaign_packages,
    write_campaign_report,
    write_campaign_submission,
    REAL_IMPORT_CONFIRMATION,
    write_ground_truth_assessment,
)


def _annotation(entry, annotator):
    has_finding = bool(entry["review_output"]["findings"])
    if has_finding:
        return Annotation("1", entry["packet_id"], entry["reviewer_track"], annotator, True, "correct", "exact", "sufficient", "accurate", "appropriate", "actionable", "unique", AbstentionJudgment.NOT_APPLICABLE.value, "Synthetic test annotation only.")
    return Annotation("1", entry["packet_id"], entry["reviewer_track"], annotator, False, None, None, None, None, None, None, None, AbstentionJudgment.APPROPRIATE.value, "Synthetic test abstention annotation only.")


def _submission(entry, annotator):
    annotation = _annotation(entry, annotator)
    return CampaignSubmission(CAMPAIGN_ID, CAMPAIGN_VERSION, CORPUS_VERSION, annotator, None, annotation)


def test_two_campaign_packages_are_equivalent_and_blinded(tmp_path):
    package = build_campaign_packages()
    a = package["packages"]["annotator_a"]
    b = package["packages"]["annotator_b"]
    assert a["entries"] == b["entries"]
    assert a["case_count"] == b["case_count"] == 30
    public = json.dumps({"a": a, "b": b}, sort_keys=True)
    for forbidden in ("ground_truth", "expected_findings", "expected_verification", "clean_pr", "command_injection"):
        assert forbidden not in public
    assert package["internal_case_map"]
    paths = write_campaign_packages(tmp_path / "campaign")
    assert paths["annotator_a"].read_bytes() != paths["annotator_b"].read_bytes()
    assert (tmp_path / "campaign" / "internal" / "case_map.json").exists()
    assert "internal_case_map" not in paths["annotator_a"].read_text(encoding="utf-8")
    instructions = (tmp_path / "campaign" / "instructions.md").read_text(encoding="utf-8")
    assert "independently discover" in instructions
    assert "ground-truth" in instructions
    assert "Do not discuss cases" in instructions


def test_submission_import_validates_identity_and_preserves_annotator_isolation(tmp_path):
    entries = build_campaign_packages()["packages"]["annotator_a"]["entries"]
    first = _submission(entries[0], "annotator_a")
    second = _submission(entries[0], "annotator_b")
    first_path = write_campaign_submission(first, tmp_path, operator_confirmation=REAL_IMPORT_CONFIRMATION)
    second_path = write_campaign_submission(second, tmp_path, operator_confirmation=REAL_IMPORT_CONFIRMATION)
    assert first_path.parent != second_path.parent
    assert import_campaign_submission(first_path, "annotator_a") == first
    with pytest.raises(ValueError):
        import_campaign_submission(first_path, "annotator_b")
    with pytest.raises(ValueError):
        write_campaign_submission(first, tmp_path, operator_confirmation=REAL_IMPORT_CONFIRMATION)
    with pytest.raises(ValueError):
        write_campaign_submission(CampaignSubmission(CAMPAIGN_ID, CAMPAIGN_VERSION, CORPUS_VERSION, "annotator_a", None, first.annotation), tmp_path)
    bad = asdict(first)
    bad["campaign_id"] = "other-campaign"
    first_path.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValueError):
        import_campaign_submission(first_path, "annotator_a")


def test_campaign_progress_and_status_distinguish_partial_and_independent_review():
    entries = build_campaign_packages()["packages"]["annotator_a"]["entries"]
    one = _submission(entries[0], "annotator_a")
    partial = campaign_progress((one,))
    assert partial["submitted_by_annotator"] == {"annotator_a": 1, "annotator_b": 0}
    assert partial["ready_for_comparison"] == 0
    assert campaign_status((one,)) == "partial_annotations"
    both = tuple(_submission(entry, annotator) for entry in entries for annotator in ("annotator_a", "annotator_b"))
    complete = campaign_progress(both)
    assert complete["complete_for_both"]
    assert complete["independently_reviewed_by_both"] == 30
    assert campaign_status(both) == "independent_multi_annotator"
    report = generate_campaign_report(both)
    assert report["status"] == "independent_multi_annotator"
    assert report["final_metrics"] is None
    assert report["synthetic_test_submissions"] == 0


def test_campaign_disagreement_and_ground_truth_records_are_explicit(tmp_path):
    entries = build_campaign_packages()["packages"]["annotator_a"]["entries"]
    entry = next(item for item in entries if item["review_output"]["findings"])
    first = _submission(entry, "annotator_a")
    different = Annotation("1", entry["packet_id"], entry["reviewer_track"], "annotator_b", True, "partially_correct", "exact", "sufficient", "accurate", "appropriate", "actionable", "unique", AbstentionJudgment.NOT_APPLICABLE.value, "Synthetic test disagreement only.")
    second = CampaignSubmission(CAMPAIGN_ID, CAMPAIGN_VERSION, CORPUS_VERSION, "annotator_b", None, different)
    disagreement = campaign_disagreements((first, second))
    assert disagreement["disagreements"]
    assessment = GroundTruthAssessment("1", CAMPAIGN_ID, CORPUS_VERSION, entries[0]["packet_id"], "groundtruth-reviewer", "yes", "exact", "sufficient", "appropriate", "attributable", "agrees", "Synthetic ground-truth review only.")
    path = write_ground_truth_assessment(assessment, tmp_path)
    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "agrees"
    with pytest.raises(ValueError):
        write_ground_truth_assessment(assessment, tmp_path)


def test_campaign_report_is_deterministic_and_preparation_is_not_completion(tmp_path):
    report = generate_campaign_report()
    assert report["status"] == "awaiting_annotations"
    assert report["human_submissions_received"] == 0
    first = write_campaign_report(report, tmp_path / "first")
    second = write_campaign_report(report, tmp_path / "second")
    assert first[0].read_bytes() == second[0].read_bytes()
    assert first[1].read_bytes() == second[1].read_bytes()
    assert "awaiting_annotations" in first[1].read_text(encoding="utf-8")
    assert "AI quality established: `False`" in first[1].read_text(encoding="utf-8")


def test_annotation_can_record_independently_discovered_finding():
    entry = next(item for item in build_campaign_packages()["packages"]["annotator_a"]["entries"] if item["review_output"]["findings"])
    finding = IndependentFinding("human-finding-1", "Independent issue", "A concrete issue found during independent review.", "src/module.py", 2, 2, "    return value\n", "medium", "medium")
    annotation = Annotation("1", entry["packet_id"], entry["reviewer_track"], "annotator_a", True, "correct", "exact", "sufficient", "accurate", "appropriate", "actionable", "unique", AbstentionJudgment.NOT_APPLICABLE.value, "Candidate assessed independently.", independent_findings=(finding,))
    restored = Annotation.from_mapping(asdict(annotation))
    assert restored.independent_findings == (finding,)
