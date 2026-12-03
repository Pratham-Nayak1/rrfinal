from dataclasses import replace
import json

import pytest

from reviewradar_ai.corpus import (
    CORPUS,
    blinded_corpus_packet,
    materialize_corpus,
    validate_corpus,
    write_corpus_report,
)


def test_corpus_has_full_fidelity_balance_and_validates():
    report = validate_corpus()
    assert report["valid"]
    assert report["counts"] == {"cases": 30, "repositories": 7, "findings": 25, "abstention_cases": 5, "clean_or_negative_cases": 7}
    assert report["ground_truth_evidence_validated"]
    assert report["packet_leakage_tests_passed"]
    assert report["human_annotations_exist"] is False
    assert report["ai_quality_established"] is False
    assert len({case.repository_id for case in CORPUS}) == 7
    assert all(len(case.head_files) >= 3 for case in CORPUS)


def test_corpus_materialization_contains_actual_source_and_diff_files(tmp_path):
    root = materialize_corpus(tmp_path / "corpus")
    assert (root / "manifest.json").exists()
    assert len(list(root.glob("*/pr-*/head/**/*.py"))) >= 30
    assert len(list(root.glob("*/pr-*/diffs/*.diff"))) >= 25
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["cases"]) == 30


def test_corpus_packet_contains_real_context_without_ground_truth_leakage():
    first = blinded_corpus_packet()
    second = blinded_corpus_packet()
    assert first == second
    assert first["packet_version"] == "2"
    assert len(first["entries"]) == 30
    assert all(len(entry["source"]["files"]) >= 3 for entry in first["entries"])
    assert all(entry["source"]["diffs"] for entry in first["entries"])
    serialized = json.dumps(first, sort_keys=True)
    for case in CORPUS:
        assert case.case_id not in serialized
        for finding in case.expected_findings:
            assert finding.finding_id not in serialized
            assert finding.classification not in serialized
    assert "ground_truth" not in serialized
    assert "expected_findings" not in serialized


@pytest.mark.parametrize("field", ["changed_paths", "diffs", "base_files", "head_files"])
def test_corpus_validation_fails_closed_for_tampered_structure(field):
    case = CORPUS[0]
    if field == "changed_paths":
        tampered = replace(case, changed_paths=("../escape.py",))
    elif field == "diffs":
        tampered = replace(case, diffs={case.changed_paths[0]: "not a diff\n"})
    elif field == "base_files":
        tampered = replace(case, base_files={**case.base_files, "../escape.py": "x\n"})
    else:
        tampered = replace(case, head_files={**case.head_files, "../escape.py": "x\n"})
    report = validate_corpus((tampered,))
    assert not report["valid"]
    assert report["errors"]


def test_corpus_validation_rejects_invalid_ground_truth_reference():
    finding = replace(CORPUS[0].expected_findings[0], file_path="src/missing.py")
    tampered = replace(CORPUS[0], expected_findings=(finding,))
    report = validate_corpus((tampered,))
    assert not report["valid"]
    assert any(error.startswith("ground_truth_reference_invalid") for error in report["errors"])


def test_corpus_report_is_deterministic_and_explicit_about_quality(tmp_path):
    report = validate_corpus()
    first = write_corpus_report(report, tmp_path / "first")
    second = write_corpus_report(report, tmp_path / "second")
    assert first[0].read_text(encoding="utf-8") == second[0].read_text(encoding="utf-8")
    assert first[1].read_text(encoding="utf-8") == second[1].read_text(encoding="utf-8")
    assert "No human annotations" in first[1].read_text(encoding="utf-8")
    assert "AI quality has not been established" in first[1].read_text(encoding="utf-8")
