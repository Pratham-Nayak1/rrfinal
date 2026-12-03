"""Offline blinded packets, annotations, adjudication, and metrics."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import StrEnum
import hashlib
import json
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Mapping

from .contracts import MAX_EVIDENCE_CHARS, MAX_FIELD_CHARS, MAX_FINDINGS, Confidence, Severity
from .benchmark_calibrated import CASES, BenchmarkCase

MAX_ID_CHARS = 120
MAX_COMMENT_CHARS = 2_000
MAX_RATIONALE_CHARS = 4_000


class IssueJudgment(StrEnum):
    CORRECT = "correct"
    PARTIALLY_CORRECT = "partially_correct"
    INCORRECT = "incorrect"
    UNSUPPORTED = "unsupported"
    AMBIGUOUS = "ambiguous"


class LocationJudgment(StrEnum):
    EXACT = "exact"
    PARTIALLY_CORRECT = "partially_correct"
    INCORRECT = "incorrect"
    NOT_APPLICABLE = "not_applicable"


class EvidenceJudgment(StrEnum):
    SUFFICIENT = "sufficient"
    PARTIALLY_SUFFICIENT = "partially_sufficient"
    INSUFFICIENT = "insufficient"
    FABRICATED = "fabricated"
    NOT_APPLICABLE = "not_applicable"


class ExplanationJudgment(StrEnum):
    ACCURATE = "accurate"
    PARTIALLY_ACCURATE = "partially_accurate"
    INACCURATE = "inaccurate"
    UNCLEAR = "unclear"


class SeverityJudgment(StrEnum):
    APPROPRIATE = "appropriate"
    OVERSTATED = "overstated"
    UNDERSTATED = "understated"
    NOT_APPLICABLE = "not_applicable"


class ActionabilityJudgment(StrEnum):
    ACTIONABLE = "actionable"
    PARTIALLY_ACTIONABLE = "partially_actionable"
    NOT_ACTIONABLE = "not_actionable"


class DuplicateJudgment(StrEnum):
    UNIQUE = "unique"
    DUPLICATE = "duplicate"
    OVERLAPPING = "overlapping"
    UNCLEAR = "unclear"


class AbstentionJudgment(StrEnum):
    APPROPRIATE = "appropriate_abstention"
    INAPPROPRIATE = "inappropriate_abstention"
    SHOULD_HAVE_ABSTAINED = "should_have_abstained"
    NOT_APPLICABLE = "not_applicable"


def _bounded_text(value: Any, name: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit or any(ord(char) < 32 and char not in "\r\n\t" for char in value):
        raise ValueError(f"invalid {name}")
    return value


def _identifier(value: Any, name: str) -> str:
    value = _bounded_text(value, name, MAX_ID_CHARS)
    if "\\" in value or "/" in value or value in {".", ".."}:
        raise ValueError(f"invalid {name}")
    return value


def _schema_version(value: Any) -> str:
    value = _bounded_text(value, "schema_version", 20)
    if value != "1":
        raise ValueError("unsupported schema_version")
    return value


def _track(value: Any) -> str:
    value = _identifier(value, "reviewer_track")
    if value not in {"bug_security", "architecture_maintainability"}:
        raise ValueError("invalid reviewer_track")
    return value


def _enum(value: Any, enum_type: type[StrEnum], name: str, optional: bool = False) -> str | None:
    if value is None and optional:
        return None
    try:
        return enum_type(value).value
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid {name}") from exc


def _optional_path(value: Any) -> str | None:
    if value is None:
        return None
    value = _bounded_text(value, "corrected_file_path", 1_000)
    if "\\" in value or value.startswith("/") or any(part in {"", ".", ".."} for part in value.split("/")):
        raise ValueError("invalid corrected_file_path")
    if any(":" in part for part in PurePosixPath(value).parts):
        raise ValueError("invalid corrected_file_path")
    return value


@dataclass(frozen=True)
class IndependentFinding:
    finding_id: str
    title: str
    description: str
    file_path: str
    start_line: int
    end_line: int
    evidence: str
    severity: str
    confidence: str

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any]) -> "IndependentFinding":
        if not isinstance(payload, Mapping) or set(payload) != set(cls.__dataclass_fields__):
            raise ValueError("invalid independent finding")
        path = _optional_path(payload.get("file_path"))
        if path is None:
            raise ValueError("invalid independent finding path")
        start = payload.get("start_line")
        end = payload.get("end_line")
        if any(isinstance(item, bool) or not isinstance(item, int) or item <= 0 for item in (start, end)) or end < start:
            raise ValueError("invalid independent finding line range")
        return cls(_identifier(payload.get("finding_id"), "finding_id"), _bounded_text(payload.get("title"), "title", 500), _bounded_text(payload.get("description"), "description", MAX_FIELD_CHARS), path, start, end, _bounded_text(payload.get("evidence"), "evidence", MAX_EVIDENCE_CHARS), _enum(payload.get("severity"), Severity, "severity"), _enum(payload.get("confidence"), Confidence, "confidence"))


@dataclass(frozen=True)
class Annotation:
    schema_version: str
    packet_id: str
    reviewer_track: str
    annotator_id: str
    has_finding: bool
    issue_correctness: str | None
    location_correctness: str | None
    evidence_quality: str | None
    explanation_quality: str | None
    severity_assessment: str | None
    actionability: str | None
    duplicate_status: str | None
    abstention_assessment: str
    rationale: str
    corrected_file_path: str | None = None
    corrected_start_line: int | None = None
    corrected_end_line: int | None = None
    duplicate_of: str | None = None
    comment: str | None = None
    independent_findings: tuple[IndependentFinding, ...] = ()

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any]) -> "Annotation":
        if not isinstance(payload, Mapping):
            raise ValueError("annotation must be an object")
        allowed = set(cls.__dataclass_fields__)
        unexpected = set(payload) - allowed
        if unexpected:
            raise ValueError(f"unexpected annotation fields: {sorted(unexpected)}")
        has_finding = payload.get("has_finding")
        if not isinstance(has_finding, bool):
            raise ValueError("invalid has_finding")
        issue = _enum(payload.get("issue_correctness"), IssueJudgment, "issue_correctness", True)
        location = _enum(payload.get("location_correctness"), LocationJudgment, "location_correctness", True)
        evidence = _enum(payload.get("evidence_quality"), EvidenceJudgment, "evidence_quality", True)
        explanation = _enum(payload.get("explanation_quality"), ExplanationJudgment, "explanation_quality", True)
        severity = _enum(payload.get("severity_assessment"), SeverityJudgment, "severity_assessment", True)
        actionability = _enum(payload.get("actionability"), ActionabilityJudgment, "actionability", True)
        duplicate = _enum(payload.get("duplicate_status"), DuplicateJudgment, "duplicate_status", True)
        abstention = _enum(payload.get("abstention_assessment"), AbstentionJudgment, "abstention_assessment")
        finding_dimensions = (issue, location, evidence, explanation, severity, actionability, duplicate)
        if has_finding and any(item is None for item in finding_dimensions):
            raise ValueError("finding annotations require all finding dimensions")
        if not has_finding and any(item is not None for item in finding_dimensions):
            raise ValueError("non-finding annotations cannot include finding dimensions")
        if has_finding and abstention != AbstentionJudgment.NOT_APPLICABLE.value:
            raise ValueError("finding annotation requires not_applicable abstention")
        if not has_finding and abstention == AbstentionJudgment.NOT_APPLICABLE.value:
            raise ValueError("abstention judgment is required without a finding")
        start = payload.get("corrected_start_line")
        end = payload.get("corrected_end_line")
        if (start is None) != (end is None) or any(isinstance(item, bool) or not isinstance(item, int) or item <= 0 for item in (start, end) if item is not None) or (start is not None and end < start):
            raise ValueError("invalid corrected line range")
        duplicate_of = payload.get("duplicate_of")
        if duplicate_of is not None:
            duplicate_of = _identifier(duplicate_of, "duplicate_of")
        comment = payload.get("comment")
        independent_payload = payload.get("independent_findings", [])
        if not isinstance(independent_payload, (list, tuple)) or len(independent_payload) > MAX_FINDINGS:
            raise ValueError("invalid independent_findings")
        independent_findings = tuple(IndependentFinding.from_mapping(item) for item in independent_payload)
        return cls(
            _schema_version(payload.get("schema_version")),
            _identifier(payload.get("packet_id"), "packet_id"),
            _track(payload.get("reviewer_track")),
            _identifier(payload.get("annotator_id"), "annotator_id"),
            has_finding, issue, location, evidence, explanation, severity,
            actionability, duplicate, abstention,
            _bounded_text(payload.get("rationale"), "rationale", MAX_RATIONALE_CHARS),
            _optional_path(payload.get("corrected_file_path")), start, end,
            duplicate_of,
            None if comment is None else _bounded_text(comment, "comment", MAX_COMMENT_CHARS),
            independent_findings,
        )


@dataclass(frozen=True)
class AdjudicationRecord:
    schema_version: str
    packet_id: str
    adjudicator_id: str
    status: str
    resolutions: Mapping[str, str]
    rationale: str
    original_submission_ids: tuple[str, ...]

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any]) -> "AdjudicationRecord":
        if not isinstance(payload, Mapping):
            raise ValueError("adjudication must be an object")
        allowed = set(cls.__dataclass_fields__)
        if set(payload) - allowed:
            raise ValueError("unexpected adjudication fields")
        if payload.get("status") not in {"resolved", "ambiguous"}:
            raise ValueError("invalid adjudication status")
        resolutions = payload.get("resolutions")
        if not isinstance(resolutions, Mapping) or not resolutions or any(not isinstance(key, str) or not isinstance(value, str) for key, value in resolutions.items()):
            raise ValueError("invalid resolutions")
        allowed_dimensions = {"issue_correctness", "location_correctness", "evidence_quality", "explanation_quality", "severity_assessment", "actionability", "duplicate_status", "abstention_assessment"}
        if any(key not in allowed_dimensions or not value.strip() or len(value) > 100 for key, value in resolutions.items()):
            raise ValueError("invalid resolution dimension")
        submissions = payload.get("original_submission_ids")
        if not isinstance(submissions, list) or not submissions or any(not isinstance(item, str) for item in submissions):
            raise ValueError("invalid original submissions")
        return cls(_schema_version(payload.get("schema_version")), _identifier(payload.get("packet_id"), "packet_id"), _identifier(payload.get("adjudicator_id"), "adjudicator_id"), payload["status"], dict(sorted(resolutions.items())), _bounded_text(payload.get("rationale"), "rationale", MAX_RATIONALE_CHARS), tuple(submissions))


def _packet_id(case_id: str, track: str) -> str:
    return "packet-" + hashlib.sha256(f"{case_id}\0{track}".encode()).hexdigest()[:20]


def _tracks(case: BenchmarkCase) -> tuple[str, ...]:
    return ("bug_security", "architecture_maintainability") if case.reviewer == "both" else (case.reviewer,)


def _has_finding(case: BenchmarkCase) -> bool:
    return case.case_id not in {"clean_source", "incomplete_source", "provider_failure", "reviewer_abstention"}


def _human_entry(case: BenchmarkCase, track: str) -> dict[str, Any]:
    finding = {"finding_id": "finding-1", "title": "Review finding", "description": "A potential issue identified in the supplied source.", "category": "review", "severity": "medium", "confidence": "high", "file_path": "src/module.py", "start_line": 2, "end_line": 2, "rationale": "Assess the claim against the supplied source and evidence.", "evidence": "    return value\n"}
    has_finding = _has_finding(case)
    return {"packet_id": _packet_id(case.case_id, track), "reviewer_track": track, "source": {"path": "src/module.py", "ref": "snapshot-ref", "content": "def process(value):\n    return value\n", "patch": "@@ -1,2 +1,2 @@\n def process(value):\n     return value\n"}, "review_output": {"status": "completed" if has_finding else "abstained", "findings": [finding] if has_finding else []}}


def generate_blinded_packet(cases: Iterable[BenchmarkCase] = CASES) -> dict[str, Any]:
    entries = [_human_entry(case, track) for case in cases for track in _tracks(case)]
    entries.sort(key=lambda item: item["packet_id"])
    return {"packet_version": "1", "entries": entries}


def generate_corpus_blinded_packet() -> dict[str, Any]:
    """Export the full-fidelity corpus without importing hidden labels."""
    from .corpus import blinded_corpus_packet

    return blinded_corpus_packet()


def write_blinded_packet(packet: Mapping[str, Any], output_root: Path) -> Path:
    output_root.mkdir(parents=True, exist_ok=True)
    path = output_root / "packet.json"
    path.write_text(json.dumps(packet, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def submit_annotation(annotation: Annotation, output_root: Path) -> Path:
    directory = output_root / "annotations" / annotation.annotator_id
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{annotation.packet_id}.json"
    if path.exists():
        raise ValueError("duplicate annotation")
    path.write_text(json.dumps(asdict(annotation), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def load_annotations(output_root: Path) -> tuple[Annotation, ...]:
    paths = sorted((output_root / "annotations").glob("*/*.json"))
    return tuple(Annotation.from_mapping(json.loads(path.read_text(encoding="utf-8"))) for path in paths)


def compare_annotations(annotations: Iterable[Annotation]) -> dict[str, Any]:
    items = tuple(annotations)
    seen: set[tuple[str, str]] = set()
    grouped: dict[str, list[Annotation]] = {}
    for item in items:
        key = (item.packet_id, item.annotator_id)
        if key in seen:
            raise ValueError("duplicate annotation")
        seen.add(key)
        grouped.setdefault(item.packet_id, []).append(item)
    dimensions = ("issue_correctness", "location_correctness", "evidence_quality", "explanation_quality", "severity_assessment", "actionability", "duplicate_status", "abstention_assessment")
    disagreements = []
    for packet_id, group in sorted(grouped.items()):
        if len(group) < 2:
            continue
        differing = [dimension for dimension in dimensions if len({getattr(item, dimension) for item in group}) > 1]
        if differing:
            disagreements.append({"packet_id": packet_id, "dimensions": differing, "annotators": sorted(item.annotator_id for item in group)})
    return {"submissions": len(items), "packets_compared": sum(len(group) >= 2 for group in grouped.values()), "disagreements": disagreements}


def write_adjudication(record: AdjudicationRecord, output_root: Path) -> Path:
    directory = output_root / "adjudications"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{record.packet_id}.json"
    if path.exists():
        raise ValueError("adjudication already exists")
    path.write_text(json.dumps(asdict(record), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def _ratio(numerator: int, denominator: int, definition: str) -> dict[str, Any]:
    return {"value": round(numerator / denominator, 6) if denominator else None, "numerator": numerator, "denominator": denominator, "definition": definition}


def _case_for_packet(packet_id: str, track: str, cases: Iterable[BenchmarkCase]) -> BenchmarkCase:
    for case in cases:
        if track in _tracks(case) and _packet_id(case.case_id, track) == packet_id:
            return case
    raise ValueError("unknown packet")


def _metrics(annotations: tuple[Annotation, ...], track: str, cases: Iterable[BenchmarkCase]) -> dict[str, Any]:
    selected = tuple(item for item in annotations if item.reviewer_track == track)
    usable = tuple(item for item in selected if not any(value == "ambiguous" for value in (item.issue_correctness, item.location_correctness, item.evidence_quality, item.explanation_quality)))
    findings = tuple(item for item in usable if item.has_finding)
    no_issue = tuple(item for item in usable if _case_for_packet(item.packet_id, track, cases).ground_truth_issue in {"none", "unknown"})
    positive = tuple(item for item in usable if _case_for_packet(item.packet_id, track, cases).ground_truth_issue not in {"none", "unknown"})
    false_positives = tuple(item for item in no_issue if item.has_finding)
    missed = tuple(item for item in positive if not item.has_finding or item.issue_correctness in {IssueJudgment.INCORRECT.value, IssueJudgment.UNSUPPORTED.value})
    applicable = lambda field: tuple(item for item in findings if getattr(item, field) not in {None, "not_applicable"})
    abstentions = tuple(item for item in selected if not item.has_finding and item.abstention_assessment != AbstentionJudgment.NOT_APPLICABLE.value)
    return {"annotation_count": len(selected), "finding_count": len(findings), "issue_precision": _ratio(sum(item.issue_correctness == IssueJudgment.CORRECT.value for item in findings), len(findings), "correct findings divided by annotated findings; ambiguous cases excluded"), "issue_recall": _ratio(sum(item.issue_correctness == IssueJudgment.CORRECT.value for item in positive if item.has_finding), len(positive), "correct findings divided by annotated ground-truth issue cases; ambiguous cases excluded"), "false_positive_count": len(false_positives), "false_positive_rate": _ratio(len(false_positives), len(no_issue), "false-positive findings divided by annotated no-issue cases"), "missed_issue_count": len(missed), "location_accuracy": _ratio(sum(item.location_correctness == LocationJudgment.EXACT.value for item in applicable("location_correctness")), len(applicable("location_correctness")), "exact locations divided by applicable location judgments"), "evidence_sufficiency": _ratio(sum(item.evidence_quality == EvidenceJudgment.SUFFICIENT.value for item in applicable("evidence_quality")), len(applicable("evidence_quality")), "sufficient evidence divided by applicable evidence judgments"), "explanation_accuracy": _ratio(sum(item.explanation_quality == ExplanationJudgment.ACCURATE.value for item in applicable("explanation_quality")), len(applicable("explanation_quality")), "accurate explanations divided by applicable explanation judgments"), "severity_calibration": _ratio(sum(item.severity_assessment == SeverityJudgment.APPROPRIATE.value for item in applicable("severity_assessment")), len(applicable("severity_assessment")), "appropriate severity divided by applicable severity judgments"), "actionability": _ratio(sum(item.actionability == ActionabilityJudgment.ACTIONABLE.value for item in applicable("actionability")), len(applicable("actionability")), "actionable findings divided by applicable actionability judgments"), "duplicate_rate": _ratio(sum(item.duplicate_status == DuplicateJudgment.DUPLICATE.value for item in applicable("duplicate_status")), len(applicable("duplicate_status")), "duplicate findings divided by applicable duplicate judgments"), "appropriate_abstention_rate": _ratio(sum(item.abstention_assessment == AbstentionJudgment.APPROPRIATE.value for item in abstentions), len(abstentions), "appropriate abstentions divided by abstention judgments"), "inappropriate_abstention_count": sum(item.abstention_assessment in {AbstentionJudgment.INAPPROPRIATE.value, AbstentionJudgment.SHOULD_HAVE_ABSTAINED.value} for item in abstentions)}


def generate_evaluation_report(annotations: Iterable[Annotation] = (), adjudications: Iterable[AdjudicationRecord] = (), cases: Iterable[BenchmarkCase] = CASES) -> dict[str, Any]:
    annotations = tuple(annotations)
    adjudications = tuple(adjudications)
    cases = tuple(cases)
    comparison = compare_annotations(annotations)
    annotators = sorted({item.annotator_id for item in annotations})
    if not annotations:
        status = "no_human_annotations"
    elif adjudications:
        status = "completed_adjudication"
    elif len(annotators) == 1:
        status = "single_annotator"
    else:
        status = "independent_multi_annotator"
    case_count = sum(len(_tracks(case)) for case in cases)
    return {"report_version": "1", "benchmark_version": "phase36", "status": status, "human_adjudication_occurred": bool(adjudications), "case_count": case_count, "finding_count": sum(_has_finding(case) for case in cases for _ in _tracks(case)), "annotation_count": len(annotations), "distinct_annotators": len(annotators), "annotators": annotators, "single_annotator_mode": len(annotators) == 1, "multi_annotator_mode": len(annotators) >= 2, "resolved_disagreements": len(adjudications), "unresolved_disagreements": len(comparison["disagreements"]), "disagreement": comparison, "missing_annotation_count": max(0, case_count - len(annotations)), "exclusions": {"ambiguous": sum(1 for item in annotations if "ambiguous" in asdict(item).values()), "incomplete_snapshot": 0, "provider_failed": 0}, "reviewers": {track: _metrics(annotations, track, cases) for track in ("bug_security", "architecture_maintainability")}, "limitations": ["No human annotations have been collected." if not annotations else "Metrics reflect submitted annotations only.", "Metrics do not establish production AI quality."]}


def write_evaluation_report(report: Mapping[str, Any], output_root: Path) -> tuple[Path, Path]:
    output_root.mkdir(parents=True, exist_ok=True)
    json_path = output_root / "phase363_adjudication.json"
    markdown_path = output_root / "phase363_adjudication.md"
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    lines = ["# Phase 3.6.3 AI Evaluation Report", "", f"Status: `{report['status']}`", f"Human adjudication occurred: `{report['human_adjudication_occurred']}`", f"Cases: {report['case_count']}", f"Findings: {report['finding_count']}", f"Annotations: {report['annotation_count']}", f"Annotators: {report['distinct_annotators']}", f"Resolved disagreements: {report['resolved_disagreements']}", f"Unresolved disagreements: {report['unresolved_disagreements']}", "", "| Reviewer | Annotations | Issue precision | Issue recall | False-positive rate | Location accuracy | Evidence sufficiency |", "|---|---:|---:|---:|---:|---:|---:|"]
    for track, metrics in report["reviewers"].items():
        values = [metrics[key]["value"] for key in ("issue_precision", "issue_recall", "false_positive_rate", "location_accuracy", "evidence_sufficiency")]
        lines.append(f"| {track} | {metrics['annotation_count']} | {values[0]} | {values[1]} | {values[2]} | {values[3]} | {values[4]} |")
    lines.extend(["", "Limitations:", *[f"- {item}" for item in report["limitations"]], "", "This report preserves the distinction between no annotations, single-annotator review, independent multi-annotator review, and completed adjudication. It does not establish production AI quality.", ""])
    markdown_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, markdown_path
