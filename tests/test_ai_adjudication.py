from dataclasses import asdict
import json

import pytest

from reviewradar_ai.adjudication import (
    AbstentionJudgment,
    AdjudicationRecord,
    Annotation,
    generate_blinded_packet,
    generate_evaluation_report,
    compare_annotations,
    load_annotations,
    submit_annotation,
    write_adjudication,
    write_blinded_packet,
    write_evaluation_report,
)


def _finding_annotation(packet_id, annotator="human-a", issue="correct", track="bug_security"):
    return Annotation(
        "1", packet_id, track, annotator, True, issue, "exact", "sufficient", "accurate", "appropriate", "actionable", "unique", AbstentionJudgment.NOT_APPLICABLE.value, "The evidence supports the finding.",
    )


def _abstention_annotation(packet_id, annotator="human-a"):
    return Annotation("1", packet_id, "bug_security", annotator, False, None, None, None, None, None, None, None, AbstentionJudgment.APPROPRIATE.value, "The available context is insufficient.")


def test_blinded_packet_is_stable_and_does_not_leak_benchmark_answers(tmp_path):
    first = generate_blinded_packet()
    second = generate_blinded_packet()
    assert first == second
    assert len(first["entries"]) == 18
    assert {entry["reviewer_track"] for entry in first["entries"]} == {"bug_security", "architecture_maintainability"}
    serialized = json.dumps(first, sort_keys=True)
    for forbidden in ("ground_truth_issue", "expected_verification", "expected_aggregation", "clean_source", "fabricated_location"):
        assert forbidden not in serialized
    path = write_blinded_packet(first, tmp_path / "packet")
    assert json.loads(path.read_text(encoding="utf-8")) == first


def test_annotation_validation_rejects_malformed_or_inconsistent_input():
    packet_id = generate_blinded_packet()["entries"][0]["packet_id"]
    valid = asdict(_finding_annotation(packet_id))
    assert Annotation.from_mapping(valid) == _finding_annotation(packet_id)
    with pytest.raises(ValueError):
        Annotation.from_mapping({**valid, "issue_correctness": "maybe"})
    with pytest.raises(ValueError):
        Annotation.from_mapping({**valid, "corrected_file_path": "../secret.py"})
    with pytest.raises(ValueError):
        Annotation.from_mapping({**valid, "evidence_quality": None})
    with pytest.raises(ValueError):
        Annotation.from_mapping({**valid, "reviewer_track": "unknown"})


def test_independent_annotations_are_isolated_and_disagreements_are_explicit(tmp_path):
    packet_id = next(entry["packet_id"] for entry in generate_blinded_packet()["entries"] if entry["reviewer_track"] == "bug_security" and entry["review_output"]["findings"])
    first = _finding_annotation(packet_id, "human-a")
    second = _finding_annotation(packet_id, "human-b", "partially_correct")
    submit_annotation(first, tmp_path)
    submit_annotation(second, tmp_path)
    assert {item.annotator_id for item in load_annotations(tmp_path)} == {"human-a", "human-b"}
    comparison = compare_annotations((first, second))
    assert comparison["packets_compared"] == 1
    assert comparison["disagreements"][0]["dimensions"] == ["issue_correctness"]
    with pytest.raises(ValueError):
        submit_annotation(first, tmp_path)


def test_adjudication_preserves_original_annotations(tmp_path):
    packet_id = next(entry["packet_id"] for entry in generate_blinded_packet()["entries"] if entry["review_output"]["findings"])
    first = _finding_annotation(packet_id, "human-a")
    second = _finding_annotation(packet_id, "human-b", "partially_correct")
    submit_annotation(first, tmp_path)
    submit_annotation(second, tmp_path)
    record = AdjudicationRecord.from_mapping({"schema_version": "1", "packet_id": packet_id, "adjudicator_id": "human-adjudicator", "status": "resolved", "resolutions": {"issue_correctness": "correct"}, "rationale": "The exact evidence supports the finding.", "original_submission_ids": ["human-a", "human-b"]})
    write_adjudication(record, tmp_path)
    assert len(list((tmp_path / "annotations").glob("*/*.json"))) == 2
    with pytest.raises(ValueError):
        write_adjudication(record, tmp_path)


def test_reports_distinguish_no_annotations_single_and_multi_annotator(tmp_path):
    empty = generate_evaluation_report()
    assert empty["status"] == "no_human_annotations"
    assert empty["human_adjudication_occurred"] is False
    assert empty["reviewers"]["architecture_maintainability"]["issue_precision"]["value"] is None

    bug_packet = next(entry["packet_id"] for entry in generate_blinded_packet()["entries"] if entry["reviewer_track"] == "bug_security" and entry["review_output"]["findings"])
    arch_packet = next(entry["packet_id"] for entry in generate_blinded_packet()["entries"] if entry["reviewer_track"] == "architecture_maintainability" and entry["review_output"]["findings"])
    single = generate_evaluation_report((_finding_annotation(bug_packet),))
    assert single["status"] == "single_annotator"
    assert single["reviewers"]["bug_security"]["issue_precision"]["denominator"] == 1
    assert single["reviewers"]["architecture_maintainability"]["annotation_count"] == 0
    multi = generate_evaluation_report((_finding_annotation(bug_packet, "human-a"), _finding_annotation(arch_packet, "human-b", track="architecture_maintainability")))
    assert multi["status"] == "independent_multi_annotator"
    paths = write_evaluation_report(empty, tmp_path / "report")
    assert paths[0].read_text(encoding="utf-8").find('"status": "no_human_annotations"') >= 0
    assert "No human annotations" in paths[1].read_text(encoding="utf-8")


def test_abstention_annotation_is_valid_without_finding_dimensions():
    packet_id = next(entry["packet_id"] for entry in generate_blinded_packet()["entries"] if not entry["review_output"]["findings"])
    annotation = _abstention_annotation(packet_id)
    assert Annotation.from_mapping(asdict(annotation)).has_finding is False
