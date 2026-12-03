"""Synthetic end-to-end rehearsal; never a human-evaluation result."""

from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path
from typing import Any

from .adjudication import AbstentionJudgment, AdjudicationRecord, Annotation, IndependentFinding, write_adjudication
from .campaign import CampaignSubmission, GroundTruthAssessment, build_campaign_packages, campaign_disagreements, campaign_progress, preserve_and_import_submission, write_ground_truth_assessment


def _assert_isolated_root(root: Path) -> None:
    if root.exists() and (root.is_symlink() or getattr(root, "is_junction", lambda: False)()):
        raise ValueError("dry-run root cannot be a symlink or junction")
    resolved = root.resolve()
    protected = tuple(Path(path).resolve() for path in ("reports/ai_review_campaign/package", "reports/ai_review_campaign/report", "reports/ai_review_campaign/submissions"))
    for path in protected:
        if resolved == path or resolved in path.parents or path in resolved.parents:
            raise ValueError("dry-run root overlaps real campaign storage")


def _annotation(entry: dict[str, Any], annotator: str, index: int) -> Annotation:
    has_finding = bool(entry["review_output"]["findings"])
    if not has_finding:
        return Annotation("1", entry["packet_id"], entry["reviewer_track"], annotator, False, None, None, None, None, None, None, None, AbstentionJudgment.APPROPRIATE.value if index % 11 else AbstentionJudgment.SHOULD_HAVE_ABSTAINED.value, "Synthetic rehearsal annotation; not human evidence.")
    issue = "partially_correct" if annotator == "annotator_b" and index % 7 == 0 else "correct"
    independent = ()
    if index == 1:
        independent = (IndependentFinding("synthetic-independent-1", "Additional test issue", "Synthetic rehearsal finding only.", entry["review_output"]["findings"][0]["file_path"], entry["review_output"]["findings"][0]["start_line"], entry["review_output"]["findings"][0]["end_line"], entry["review_output"]["findings"][0]["evidence"], "medium", "medium"),)
    return Annotation("1", entry["packet_id"], entry["reviewer_track"], annotator, True, issue, "exact", "sufficient", "accurate", "appropriate", "actionable", "unique", AbstentionJudgment.NOT_APPLICABLE.value, "Synthetic rehearsal annotation; not human evidence.", independent_findings=independent)


def run_dry_run(root: Path) -> dict[str, Any]:
    """Exercise real-format intake, comparison, provenance, and adjudication in isolation."""
    _assert_isolated_root(root)
    package = build_campaign_packages()
    entries = package["packages"]["annotator_a"]["entries"]
    incoming = root / "incoming"
    receipts = []
    submissions = []
    for annotator in ("annotator_a", "annotator_b"):
        directory = incoming / annotator
        directory.mkdir(parents=True, exist_ok=True)
        for index, entry in enumerate(entries):
            annotation = _annotation(entry, annotator, index)
            submission = CampaignSubmission("reviewradar-phase364b", "1", "phase364a-v1", annotator, f"2026-11-09T00:00:{index:02d}Z", annotation, True)
            path = directory / f"case-{index:02d}.json"
            path.write_text(json.dumps(asdict(submission), indent=2, sort_keys=True) + "\n", encoding="utf-8")
            receipt = preserve_and_import_submission(path, root / "intake", annotator, f"2026-11-09T01:00:{index:02d}Z", allow_synthetic=True)
            receipts.append(receipt)
            submissions.append(receipt.submission)
    progress = campaign_progress(submissions)
    disagreements = campaign_disagreements(submissions)
    ground_truth_assessments = []
    for index, entry in enumerate(entries):
        assessment = GroundTruthAssessment("1", "reviewradar-phase364b", "phase364a-v1", entry["packet_id"], "synthetic-groundtruth-reviewer", "yes" if entry["review_output"]["findings"] else "no", "exact", "sufficient", "appropriate", "attributable", "ambiguous" if index % 9 == 0 else "agrees", "Synthetic rehearsal assessment; not human evidence.")
        write_ground_truth_assessment(assessment, root / "ground_truth")
        ground_truth_assessments.append(assessment)
    adjudications = 0
    if disagreements["disagreements"]:
        first = disagreements["disagreements"][0]
        record = AdjudicationRecord("1", first["packet_id"], "synthetic-adjudicator", "ambiguous", {dimension: "unresolved" for dimension in first["dimensions"]}, "Synthetic rehearsal adjudication; no human decision.", tuple(first["annotators"]))
        write_adjudication(record, root)
        adjudications = 1
    return {"status": "synthetic_dry_run_only", "campaign_id": "reviewradar-phase364b", "corpus_version": "phase364a-v1", "case_count": 30, "synthetic_submissions": len(submissions), "actual_human_submissions": 0, "preserved_submission_artifacts": len(receipts), "submission_sha256_count": len({receipt.original_sha256 for receipt in receipts}), "progress": progress, "disagreements": disagreements, "ground_truth_assessments": len(ground_truth_assessments), "synthetic_adjudication_records": adjudications, "ai_quality_established": False, "campaign_state_modified": False, "limitations": ["All submissions, assessments, and adjudication records are synthetic rehearsal data.", "This report must not be imported as campaign evidence.", "No AI-generated output or human quality claim is represented."]}


def write_dry_run_report(report: dict[str, Any], root: Path) -> tuple[Path, Path]:
    root.mkdir(parents=True, exist_ok=True)
    json_path = root / "phase37_synthetic_dry_run.json"
    markdown_path = root / "phase37_synthetic_dry_run.md"
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    progress = report["progress"]
    lines = ["# Phase 3.7 Synthetic Workflow Rehearsal", "", "Status: `synthetic_dry_run_only`", "", "This is not human-evaluation evidence and must not be imported into the real campaign.", "", f"Cases: {report['case_count']}", f"Synthetic submissions: {report['synthetic_submissions']}", f"Actual human submissions: {report['actual_human_submissions']}", f"Preserved artifacts: {report['preserved_submission_artifacts']}", f"Paired cases: {progress['independently_reviewed_by_both']}", f"Ready for comparison: {progress['ready_for_comparison']}", f"Disagreement records: {len(report['disagreements']['disagreements'])}", f"Ground-truth rehearsal assessments: {report['ground_truth_assessments']}", f"Synthetic adjudication records: {report['synthetic_adjudication_records']}", "", "AI quality established: `False`", "Campaign state modified: `False`", ""]
    markdown_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, markdown_path
