"""Offline two-annotator campaign packaging and intake."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any, Iterable, Mapping

from .adjudication import Annotation, compare_annotations
from .corpus import CORPUS, CORPUS_VERSION, blinded_corpus_packet

CAMPAIGN_ID = "reviewradar-phase364b"
CAMPAIGN_VERSION = "1"
ANNOTATORS = ("annotator_a", "annotator_b")
REAL_IMPORT_CONFIRMATION = "IMPORT_REAL_CAMPAIGN_SUBMISSION"


def _text(value: Any, name: str, limit: int = 4_000) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit or any(ord(char) < 32 and char not in "\r\n\t" for char in value):
        raise ValueError(f"invalid {name}")
    return value


def _id(value: Any, name: str) -> str:
    value = _text(value, name, 120)
    if "/" in value or "\\" in value or value in {".", ".."}:
        raise ValueError(f"invalid {name}")
    return value


def _instructions() -> str:
    return """# ReviewRadar Human Evaluation Instructions

You are reviewing a blinded synthetic pull-request packet. Do not execute any
supplied repository code. Inspect the complete source files and the PR diff as
text only.

First inspect every supplied source file and the complete PR diff. Candidate
findings are untrusted hypotheses, not expected answers. Decide whether each
candidate is actually supported by the source and diff, and record any
additional issue you independently discover in `independent_findings`.
Separate a real defect from a style preference. Check the file path, line
range, quoted evidence, explanation, severity, actionability, and whether the
finding is in changed code. A defect in unchanged code is not attributable to
the PR.

Use `ambiguous` when the available source does not establish a single answer.
Use `unsupported` when the claim is not supported by the supplied evidence.
Use abstention when the relevant behavior cannot be established without
missing context, execution, external systems, or assumptions not present in
the packet. Mark duplicates only when the finding is the same issue as another
finding; use overlap when the issues are related but independently actionable.

Review independently. Do not infer an expected answer from the packet ID,
filename, ordering, candidate title, or metadata. Do not add ground-truth
labels to the submission. Do not discuss cases with the other annotator before
submitting and do not inspect the other annotator's files. Do not assume every
case contains a defect. Report uncertainty instead of inventing findings.
Preserve your original annotation file after submission; a later adjudication
must not overwrite it.

Submit one validated JSON envelope per packet ID using schema version `1` and
the campaign/corpus identities in the package metadata. Contact the campaign
owner if a packet is malformed or source context is incomplete.
"""


def build_campaign_packages() -> dict[str, Any]:
    packet = blinded_corpus_packet()
    public = {"campaign_id": CAMPAIGN_ID, "campaign_version": CAMPAIGN_VERSION, "corpus_version": CORPUS_VERSION, "annotation_schema_version": "1", "case_count": len(packet["entries"]), "reviewer_tracks": ["bug_security", "architecture_maintainability"], "instructions": "instructions.md", "entries": packet["entries"]}
    return {"campaign": {"campaign_id": CAMPAIGN_ID, "campaign_version": CAMPAIGN_VERSION, "corpus_version": CORPUS_VERSION, "case_count": len(packet["entries"]), "status": "campaign_prepared", "human_annotations_exist": False, "ai_quality_established": False}, "packages": {annotator: {**public, "annotator_id": annotator} for annotator in ANNOTATORS}, "internal_case_map": {entry["packet_id"]: {"case_id": case.case_id, "reviewer_track": entry["reviewer_track"]} for case in CORPUS for entry in blinded_corpus_packet()["entries"] if entry["packet_id"].startswith("packet-") and entry["packet_id"] == "packet-" + __import__("hashlib").sha256(f"{CORPUS_VERSION}\0{case.case_id}\0{entry['reviewer_track']}".encode()).hexdigest()[:20]}}


def write_campaign_packages(root: Path) -> dict[str, Path]:
    package = build_campaign_packages()
    paths: dict[str, Path] = {}
    root.mkdir(parents=True, exist_ok=True)
    (root / "instructions.md").write_text(_instructions(), encoding="utf-8")
    (root / "campaign.json").write_text(json.dumps(package["campaign"], indent=2, sort_keys=True) + "\n", encoding="utf-8")
    internal = root / "internal"
    internal.mkdir(exist_ok=True)
    (internal / "case_map.json").write_text(json.dumps(package["internal_case_map"], indent=2, sort_keys=True) + "\n", encoding="utf-8")
    for annotator, value in package["packages"].items():
        directory = root / annotator
        directory.mkdir(exist_ok=True)
        path = directory / "package.json"
        path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        paths[annotator] = path
    return paths


@dataclass(frozen=True)
class CampaignSubmission:
    campaign_id: str
    campaign_version: str
    corpus_version: str
    annotator_id: str
    submitted_at: str | None
    annotation: Annotation
    synthetic: bool = False

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any], valid_packet_ids: set[str], expected_annotator: str | None = None, allow_synthetic: bool = False) -> "CampaignSubmission":
        if not isinstance(payload, Mapping) or set(payload) - {"campaign_id", "campaign_version", "corpus_version", "annotator_id", "submitted_at", "annotation", "synthetic"}:
            raise ValueError("invalid campaign submission envelope")
        synthetic = payload.get("synthetic", False)
        if not isinstance(synthetic, bool) or (synthetic and not allow_synthetic):
            raise ValueError("synthetic submissions are not eligible for the real campaign")
        annotator = _id(payload.get("annotator_id"), "annotator_id")
        if annotator not in ANNOTATORS or (expected_annotator is not None and annotator != expected_annotator):
            raise ValueError("invalid annotator identity")
        annotation = Annotation.from_mapping(payload.get("annotation"))
        if annotation.packet_id not in valid_packet_ids or annotation.annotator_id != annotator:
            raise ValueError("unknown or mismatched packet annotation")
        submitted_at = payload.get("submitted_at")
        if submitted_at is not None:
            submitted_at = _text(submitted_at, "submitted_at", 100)
        if payload.get("campaign_id") != CAMPAIGN_ID or payload.get("campaign_version") != CAMPAIGN_VERSION or payload.get("corpus_version") != CORPUS_VERSION:
            raise ValueError("campaign identity mismatch")
        return cls(CAMPAIGN_ID, CAMPAIGN_VERSION, CORPUS_VERSION, annotator, submitted_at, annotation, synthetic)


def _valid_packet_ids() -> set[str]:
    return {entry["packet_id"] for entry in blinded_corpus_packet()["entries"]}


def write_campaign_submission(submission: CampaignSubmission, root: Path, *, operator_confirmation: str | None = None) -> Path:
    if submission.synthetic:
        raise ValueError("synthetic submissions cannot enter the real campaign")
    if operator_confirmation != REAL_IMPORT_CONFIRMATION:
        raise ValueError("operator confirmation is required for real campaign writes")
    directory = root / "submissions" / submission.annotator_id
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{submission.annotation.packet_id}.json"
    if path.exists():
        raise ValueError("duplicate submission")
    path.write_text(json.dumps(asdict(submission), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def import_campaign_submission(path: Path, expected_annotator: str | None = None) -> CampaignSubmission:
    return CampaignSubmission.from_mapping(json.loads(path.read_text(encoding="utf-8")), _valid_packet_ids(), expected_annotator)


@dataclass(frozen=True)
class SubmissionReceipt:
    submission: CampaignSubmission
    original_filename: str
    original_sha256: str
    original_path: str
    imported_at: str


def preserve_and_import_submission(path: Path, root: Path, expected_annotator: str | None = None, imported_at: str | None = None, *, operator_confirmation: str | None = None, allow_synthetic: bool = False) -> SubmissionReceipt:
    """Validate a submission while preserving its original bytes immutably."""
    raw = path.read_bytes()
    submission = CampaignSubmission.from_mapping(json.loads(raw.decode("utf-8")), _valid_packet_ids(), expected_annotator, allow_synthetic)
    if not allow_synthetic and operator_confirmation != REAL_IMPORT_CONFIRMATION:
        raise ValueError("operator confirmation is required for real campaign imports")
    timestamp = imported_at or datetime.now(timezone.utc).isoformat()
    if not isinstance(timestamp, str) or not timestamp.strip():
        raise ValueError("invalid imported_at")
    directory = root / "originals" / submission.annotator_id
    directory.mkdir(parents=True, exist_ok=True)
    original_path = directory / f"{submission.annotation.packet_id}--{path.name}"
    if original_path.exists():
        raise ValueError("duplicate preserved submission")
    original_path.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    receipt = SubmissionReceipt(submission, path.name, digest, str(original_path), timestamp)
    receipt_path = root / "receipts" / submission.annotator_id / f"{submission.annotation.packet_id}.json"
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    if receipt_path.exists():
        raise ValueError("duplicate submission receipt")
    receipt_path.write_text(json.dumps({"original_filename": receipt.original_filename, "original_sha256": receipt.original_sha256, "original_path": receipt.original_path, "imported_at": receipt.imported_at}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return receipt


def load_campaign_submissions(root: Path) -> tuple[CampaignSubmission, ...]:
    submissions: list[CampaignSubmission] = []
    for path in sorted((root / "submissions").glob("*/*.json")):
        submissions.append(import_campaign_submission(path, path.parent.name))
    return tuple(submissions)


def campaign_progress(submissions: Iterable[CampaignSubmission] = (), invalid_submissions: int = 0, duplicate_submissions: int = 0) -> dict[str, Any]:
    submissions = tuple(submissions)
    total = len(_valid_packet_ids())
    by_annotator = {annotator: {item.annotation.packet_id for item in submissions if item.annotator_id == annotator} for annotator in ANNOTATORS}
    both = by_annotator[ANNOTATORS[0]] & by_annotator[ANNOTATORS[1]]
    only_one = by_annotator[ANNOTATORS[0]] ^ by_annotator[ANNOTATORS[1]]
    missing = set(_valid_packet_ids()) - (by_annotator[ANNOTATORS[0]] | by_annotator[ANNOTATORS[1]])
    return {"total_cases": total, "cases_assigned": {annotator: total for annotator in ANNOTATORS}, "submitted_by_annotator": {annotator: len(by_annotator[annotator]) for annotator in ANNOTATORS}, "independently_reviewed_by_both": len(both), "reviewed_by_only_one": len(only_one), "missing_annotations": len(missing) * 2 + len(only_one), "invalid_submissions": invalid_submissions, "duplicate_submissions": duplicate_submissions, "ready_for_comparison": len(both), "complete_for_both": len(both) == total, "submission_count": len(submissions)}


def campaign_disagreements(submissions: Iterable[CampaignSubmission]) -> dict[str, Any]:
    annotations = tuple(item.annotation for item in submissions)
    return compare_annotations(annotations)


@dataclass(frozen=True)
class GroundTruthAssessment:
    schema_version: str
    campaign_id: str
    corpus_version: str
    packet_id: str
    reviewer_id: str
    issue_exists: str
    location_assessment: str
    evidence_assessment: str
    severity_assessment: str
    attribution_assessment: str
    status: str
    rationale: str

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any]) -> "GroundTruthAssessment":
        fields = set(cls.__dataclass_fields__)
        if not isinstance(payload, Mapping) or set(payload) != fields:
            raise ValueError("invalid ground-truth assessment")
        if payload.get("schema_version") != "1" or payload.get("campaign_id") != CAMPAIGN_ID or payload.get("corpus_version") != CORPUS_VERSION:
            raise ValueError("ground-truth identity mismatch")
        values = {name: _text(payload.get(name), name) for name in fields if name not in {"schema_version", "campaign_id", "corpus_version"}}
        if values["packet_id"] not in _valid_packet_ids():
            raise ValueError("unknown ground-truth packet")
        if values["status"] not in {"agrees", "disagrees", "ambiguous"}:
            raise ValueError("invalid ground-truth status")
        if values["issue_exists"] not in {"yes", "no", "uncertain"}:
            raise ValueError("invalid issue_exists")
        return cls("1", CAMPAIGN_ID, CORPUS_VERSION, values["packet_id"], values["reviewer_id"], values["issue_exists"], values["location_assessment"], values["evidence_assessment"], values["severity_assessment"], values["attribution_assessment"], values["status"], values["rationale"])


def write_ground_truth_assessment(assessment: GroundTruthAssessment, root: Path) -> Path:
    directory = root / "ground_truth_reviews" / assessment.reviewer_id
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{assessment.packet_id}.json"
    if path.exists():
        raise ValueError("duplicate ground-truth assessment")
    path.write_text(json.dumps(asdict(assessment), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def campaign_status(submissions: Iterable[CampaignSubmission] = (), adjudication_count: int = 0) -> str:
    progress = campaign_progress(submissions)
    if not submissions:
        return "awaiting_annotations"
    if not progress["complete_for_both"]:
        return "partial_annotations"
    disagreements = campaign_disagreements(submissions)["disagreements"]
    if adjudication_count:
        return "completed_adjudication"
    return "awaiting_adjudication" if disagreements else "independent_multi_annotator"


def generate_campaign_report(submissions: Iterable[CampaignSubmission] = (), adjudication_count: int = 0, invalid_submissions: int = 0, duplicate_submissions: int = 0) -> dict[str, Any]:
    submissions = tuple(submissions)
    progress = campaign_progress(submissions, invalid_submissions, duplicate_submissions)
    status = campaign_status(submissions, adjudication_count)
    return {"report_version": "1", "campaign_id": CAMPAIGN_ID, "campaign_version": CAMPAIGN_VERSION, "corpus_version": CORPUS_VERSION, "status": status, "progress": progress, "disagreements": campaign_disagreements(submissions), "ground_truth": {"original_preserved": True, "assessments_received": 0, "revised_records": 0}, "human_submissions_received": len(submissions), "synthetic_test_submissions": 0, "independent_human_evaluation_started": bool(submissions), "adjudication_completed": status == "completed_adjudication", "ai_quality_established": False, "final_metrics": None, "limitations": ["No human submissions have been collected." if not submissions else "Final metrics require complete independent submissions and explicit adjudication.", "This package does not generate or fabricate annotations."]}


def write_campaign_report(report: Mapping[str, Any], root: Path) -> tuple[Path, Path]:
    root.mkdir(parents=True, exist_ok=True)
    json_path = root / "phase364b_campaign.json"
    markdown_path = root / "phase364b_campaign.md"
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    progress = report["progress"]
    lines = ["# Phase 3.6.4B Human Evaluation Campaign", "", f"Status: `{report['status']}`", f"Campaign: `{report['campaign_id']}`", f"Cases: {progress['total_cases']}", f"Submitted: {report['human_submissions_received']}", f"Annotator A: {progress['submitted_by_annotator']['annotator_a']}", f"Annotator B: {progress['submitted_by_annotator']['annotator_b']}", f"Ready for comparison: {progress['ready_for_comparison']}", f"Missing annotations: {progress['missing_annotations']}", f"AI quality established: `{report['ai_quality_established']}`", "", "No human submissions are included in this preparation artifact.", ""]
    markdown_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, markdown_path
