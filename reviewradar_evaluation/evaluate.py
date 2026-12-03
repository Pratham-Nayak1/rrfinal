"""Run the real Ruff and Bandit adapters against safe source-text fixtures."""

from __future__ import annotations

from dataclasses import dataclass
from collections import Counter
import json
from pathlib import Path
import importlib.metadata
import sys
from types import SimpleNamespace
from typing import Any

from reviewradar_analysis import BanditAnalyzer, RuffAnalyzer, build_unified_review
from reviewradar_analysis.bandit import BanditReview
from reviewradar_analysis.ruff import RuffReview


FIXTURE_ROOT = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "reviewradar_evaluation"
DEFAULT_REPORT_ROOT = Path(__file__).resolve().parent.parent / "reports" / "static_analysis_evaluation"


@dataclass(frozen=True)
class ExpectedDiagnostic:
    analyzer: str
    rule_id: str
    path: str
    start_line: int | None
    end_line: int | None
    classification: str


@dataclass(frozen=True)
class FixtureSpec:
    fixture_id: str
    filename: str
    analyzer: str
    expected_rules: tuple[str, ...]
    fixture_file: str | None = None
    input_classification: str = "valid"
    expected_additional: tuple[ExpectedDiagnostic, ...] = ()


FIXTURES = (
    *(FixtureSpec(name, f"{name}.py", "both", ()) for name in ("clean_simple", "clean_typing", "clean_class", "clean_imports", "clean_control")),
    FixtureSpec("ruff_unused_import", "ruff_unused_import.py", "ruff", ("F401",)),
    FixtureSpec("ruff_undefined_name", "ruff_undefined_name.py", "ruff", ("F821",)),
    FixtureSpec("ruff_unused_variable", "ruff_unused_variable.py", "ruff", ("F841",)),
    FixtureSpec("ruff_import_order", "ruff_import_order.py", "ruff", ("I001",)),
    FixtureSpec("ruff_style", "ruff_style.py", "ruff", ("E401", "I001")),
    FixtureSpec("bandit_weak_hash", "bandit_weak_hash.py", "bandit", ("B324",)),
    FixtureSpec("bandit_password", "bandit_password.py", "bandit", ("B105",)),
    FixtureSpec("bandit_subprocess", "bandit_subprocess.py", "bandit", ("B602",), None, "valid", (ExpectedDiagnostic("bandit", "B404", "bandit_subprocess.py", 1, 1, "expected_additional"), ExpectedDiagnostic("bandit", "B607", "bandit_subprocess.py", 5, 5, "expected_additional"))),
    FixtureSpec("bandit_deserialization", "bandit_deserialization.py", "bandit", ("B301", "B403")),
    FixtureSpec("bandit_assert", "bandit_assert.py", "bandit", ("B101",)),
    FixtureSpec("mixed", "mixed.py", "both", ("F821", "B105", "B324")),
    FixtureSpec("syntax_invalid", "syntax_invalid.py", "both", ("SYNTAX",), "syntax_invalid.txt", "expected_invalid", (ExpectedDiagnostic("ruff", "SYNTAX", "syntax_invalid.py", 1, 2, "duplicate_diagnostic"),)),
    FixtureSpec("empty", "empty.py", "both", ()),
    FixtureSpec("unsupported_text", "notes.txt", "unsupported", (), None, "unsupported"),
)


def _detail(filename: str) -> Any:
    return SimpleNamespace(
        pull_request=SimpleNamespace(owner="fixture-org", repository="fixture-repo", number=34, head_sha="fixture-head-sha"),
        files=(SimpleNamespace(filename=filename, status="modified", patch=None),),
    )


def _finding_record(finding: Any) -> dict[str, Any]:
    if hasattr(finding, "test_id"):
        return {"analyzer": "bandit", "rule_id": finding.test_id, "rule_name": finding.test_name, "severity": finding.severity, "confidence": finding.confidence, "path": finding.path, "start_line": finding.start_line, "end_line": finding.end_line, "changed_line_status": finding.changed_line_status}
    analyzer = getattr(finding, "analyzer", "ruff")
    rule_id = getattr(finding, "rule", getattr(finding, "rule_id", None))
    return {"analyzer": analyzer, "rule_id": rule_id, "rule_name": getattr(finding, "description", getattr(finding, "rule_name", rule_id)), "severity": getattr(finding, "severity", None), "confidence": getattr(finding, "confidence", None), "path": getattr(finding, "path", getattr(finding, "file_path", None)), "start_line": getattr(finding, "start_line", None), "end_line": getattr(finding, "end_line", None), "changed_line_status": getattr(finding, "changed_line_status", None)}


def _result(spec: FixtureSpec, ruff: RuffReview, bandit: BanditReview) -> dict[str, Any]:
    actual = tuple(item.rule for item in ruff.findings) + tuple(item.test_id for item in bandit.findings)
    expected = set(spec.expected_rules)
    actual_set = set(actual)
    return {"fixture_id": spec.fixture_id, "filename": spec.filename, "analyzer": spec.analyzer, "input_classification": spec.input_classification, "expected_rules": list(spec.expected_rules), "expected_additional": [item.__dict__ for item in spec.expected_additional], "actual_rules": list(actual), "missing_rules": sorted(expected - actual_set), "unexpected_rules": sorted(actual_set - expected), "ruff_status": ruff.status, "ruff_message": ruff.files[0].message if ruff.files else None, "bandit_status": bandit.status, "bandit_message": bandit.files[0].message if bandit.files else None, "ruff_findings": [_finding_record(item) for item in ruff.findings], "bandit_findings": [_finding_record(item) for item in bandit.findings], "bandit_coverage": {"eligible_files": bandit.eligible_files, "attempted_files": bandit.attempted_files, "analyzed_files": bandit.analyzed_files, "failed_files": bandit.failed_files, "skipped_files": bandit.skipped_files, "truncated": bandit.truncated}, "passed": expected <= actual_set}


def _metric_scope(result: dict[str, Any], analyzer: str) -> bool:
    return result["analyzer"] in {analyzer, "both"} if analyzer != "both" else result["analyzer"] != "unsupported"


def _relevant_status(result: dict[str, Any], analyzer: str) -> bool:
    if analyzer == "both":
        return all(result[f"{name}_status"] == "completed" for name in ("ruff", "bandit") if result["analyzer"] in {name, "both"})
    return result[f"{analyzer}_status"] == "completed"


def _record_key(result: dict[str, Any], record: dict[str, Any]) -> tuple[Any, ...]:
    return (result["fixture_id"], record["analyzer"], record["rule_id"], record["path"], record["start_line"], record["end_line"])


def _expected_additional(result: dict[str, Any]) -> dict[tuple[Any, ...], str]:
    return {
        (result["fixture_id"], item["analyzer"], item["rule_id"], item["path"], item["start_line"], item["end_line"]): item["classification"]
        for item in result["expected_additional"]
    }


def _classify_raw_findings(result: dict[str, Any]) -> list[dict[str, Any]]:
    remaining = Counter(
        rule
        for rule in result["expected_rules"]
        if result["analyzer"] in {"both", "ruff" if not rule.startswith("B") else "bandit"}
    )
    additional = _expected_additional(result)
    classified = []
    for record in result["ruff_findings"] + result["bandit_findings"]:
        if remaining[record["rule_id"]]:
            classification = "ground_truth"
            remaining[record["rule_id"]] -= 1
        else:
            classification = additional.get(_record_key(result, record), "unexpected_additional")
        classified.append({**record, "classification": classification})
    return classified


def _records_for(result: dict[str, Any], analyzer: str, source: str) -> list[dict[str, Any]]:
    records = result["unified_findings"] if source == "unified" else result["ruff_findings"] + result["bandit_findings"] if analyzer == "both" else result[f"{analyzer}_findings"]
    if analyzer == "both" and result["analyzer"] != "both":
        records = [record for record in records if record["analyzer"] == result["analyzer"]]
    return records


def _match_metrics(results: list[dict[str, Any]], analyzer: str, source: str) -> dict[str, Any]:
    scoped = [result for result in results if _metric_scope(result, analyzer)]
    eligible = [result for result in scoped if result["input_classification"] == "valid"]
    analyzed = [result for result in eligible if _relevant_status(result, analyzer)]
    excluded = Counter()
    for result in results:
        if result["input_classification"] == "unsupported":
            excluded["unsupported_input"] += 1
        elif not _metric_scope(result, analyzer):
            excluded["no_ground_truth_scope"] += 1
        elif result["input_classification"] == "expected_invalid":
            excluded["expected_invalid_input"] += 1
        elif result not in analyzed:
            excluded["scanner_not_completed"] += 1
    expected = Counter(
        (result["fixture_id"], analyzer_name, rule)
        for result in analyzed
        for analyzer_name in (("ruff",) if analyzer == "ruff" else ("bandit",) if analyzer == "bandit" else ("ruff", "bandit") if result["analyzer"] == "both" else (result["analyzer"],))
        for rule in result["expected_rules"]
        if (analyzer_name == "ruff" and not rule.startswith("B")) or (analyzer_name == "bandit" and rule.startswith("B"))
    )
    records = [_record_key(result, record) for result in analyzed for record in _records_for(result, analyzer, source)]
    required = Counter((fixture_id, record_analyzer, rule_id) for fixture_id, record_analyzer, rule_id, _path, _start, _end in records)
    true_positive = 0
    unexpected = 0
    expected_additional = 0
    duplicate = 0
    remaining = expected.copy()
    additional = {key: value for result in analyzed for key, value in _expected_additional(result).items()}
    for key in records:
        rule_key = key[:3]
        if remaining[rule_key]:
            remaining[rule_key] -= 1
            true_positive += 1
        elif key in additional:
            if additional[key] == "duplicate_diagnostic":
                duplicate += 1
            else:
                expected_additional += 1
        else:
            unexpected += 1
    false_negative = sum(remaining.values())
    precision_denominator = true_positive + unexpected
    recall_denominator = true_positive + false_negative
    precision = true_positive / precision_denominator if precision_denominator else None
    recall = true_positive / recall_denominator if recall_denominator else None
    f1 = 2 * precision * recall / (precision + recall) if precision is not None and recall is not None and precision + recall else None
    return {"eligible_fixtures": len(eligible), "analyzed_fixtures": len(analyzed), "excluded_fixtures": sum(excluded.values()), "excluded_by_reason": dict(excluded), "expected": sum(expected.values()), "raw_predictions": len(records), "scored_predictions": true_positive + unexpected, "true_positive": true_positive, "unexpected_additional": unexpected, "expected_additional": expected_additional, "duplicate_diagnostics": duplicate, "false_positive": unexpected, "false_negative": false_negative, "precision": precision, "recall": recall, "f1": f1}


def _scanner_reliability(results: list[dict[str, Any]], analyzer: str) -> dict[str, int | float]:
    statuses = [item[f"{analyzer}_status"] for item in results]
    valid = [item for item in results if item["input_classification"] == "valid" and item["filename"].endswith(".py")]
    completed_valid = sum(item[f"{analyzer}_status"] == "completed" for item in valid)
    expected_invalid = sum(item["input_classification"] == "expected_invalid" and item[f"{analyzer}_status"] != "completed" for item in results)
    expected_invalid_handled = sum(item["input_classification"] == "expected_invalid" and item[f"{analyzer}_status"] == "completed" for item in results)
    limit_skipped = sum(item["bandit_coverage"]["skipped_files"] > 0 or item["bandit_coverage"]["truncated"] for item in results)
    unexpected_failure = sum(item["input_classification"] == "valid" and item[f"{analyzer}_status"] not in {"completed", "no_supported_python"} for item in results)
    return {
        "eligible_files": sum(item["filename"].endswith(".py") for item in results),
        "successful_valid_analysis": completed_valid,
        "valid_input_count": len(valid),
        "valid_input_success_rate": completed_valid / len(valid) if valid else None,
        "expected_invalid_rejection": expected_invalid,
        "expected_invalid_handled": expected_invalid_handled,
        "unexpected_scanner_failure": unexpected_failure,
        "unsupported_input": sum(item["input_classification"] == "unsupported" for item in results),
        "limit_skipped_input": limit_skipped,
        "overall_outcome_counts": {
            "successful_valid_analysis": completed_valid,
            "expected_invalid_rejection": expected_invalid,
            "expected_invalid_handled": expected_invalid_handled,
            "unexpected_scanner_failure": unexpected_failure,
            "unsupported_input": sum(item["input_classification"] == "unsupported" for item in results),
            "limit_skipped_input": limit_skipped,
        },
        "completed_files": statuses.count("completed"),
        "failed_files": statuses.count("failed"),
        "timed_out_files": statuses.count("timed_out"),
        "output_limit_files": statuses.count("output_limit_exceeded"),
        "malformed_output_files": sum("malformed" in (item[f"{analyzer}_message"] or "").lower() for item in results),
        "version_mismatch_files": sum("version" in (item[f"{analyzer}_message"] or "").lower() for item in results),
        "no_supported_python_files": statuses.count("no_supported_python"),
    }


def evaluate_fixtures(fixture_root: Path = FIXTURE_ROOT) -> dict[str, Any]:
    ruff_analyzer = RuffAnalyzer()
    bandit_analyzer = BanditAnalyzer()
    results: list[dict[str, Any]] = []
    for spec in FIXTURES:
        source = (fixture_root / (spec.fixture_file or spec.filename)).read_text(encoding="utf-8")
        ruff_file = ruff_analyzer.analyze(spec.filename, source) if spec.filename.endswith(".py") else None
        bandit_file = bandit_analyzer.analyze(spec.filename, source) if spec.filename.endswith(".py") else None
        ruff = RuffReview("no_supported_python") if ruff_file is None else RuffReview(ruff_file.status, ruff_file.findings, (ruff_file,))
        bandit = BanditReview("no_supported_python") if bandit_file is None else BanditReview(bandit_file.status, bandit_file.findings, (bandit_file,), 1, 1, int(bandit_file.status == "completed"), int(bandit_file.status != "completed"), 0)
        unified = build_unified_review(_detail(spec.filename), ruff, bandit)
        item = _result(spec, ruff, bandit)
        item["unified_status"] = unified.status
        item["unified_finding_count"] = len(unified.findings)
        item["unified_findings"] = [_finding_record(finding) for finding in unified.findings]
        item["observed_diagnostics"] = _classify_raw_findings(item)
        results.append(item)
    status_counts = {analyzer: {status: sum(item[f"{analyzer}_status"] == status for item in results) for status in sorted({item[f"{analyzer}_status"] for item in results})} for analyzer in ("ruff", "bandit")}
    coverage = {field: sum(item["bandit_coverage"][field] for item in results) for field in ("eligible_files", "attempted_files", "analyzed_files", "failed_files", "skipped_files")}
    versions = {"python": sys.version.split()[0]}
    for package in ("ruff", "bandit"):
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = "unavailable"
    return {"environment": versions, "fixture_count": len(results), "clean_fixture_count": sum(not item["expected_rules"] for item in results), "positive_fixture_count": sum(bool(item["expected_rules"]) for item in results), "results": results, "metrics": {"ruff_raw": _match_metrics(results, "ruff", "raw"), "bandit_raw": _match_metrics(results, "bandit", "raw"), "unified": _match_metrics(results, "both", "unified")}, "status_counts": status_counts, "scanner_reliability": {"ruff": _scanner_reliability(results, "ruff"), "bandit": _scanner_reliability(results, "bandit")}, "bandit_coverage_totals": coverage}


def write_report(report: dict[str, Any], report_root: Path = DEFAULT_REPORT_ROOT) -> tuple[Path, Path]:
    report_root.mkdir(parents=True, exist_ok=True)
    json_path = report_root / "phase34_static_analysis.json"
    markdown_path = report_root / "phase34_static_analysis.md"
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    lines = ["# ReviewRadar Phase 3.4 Static Analysis Evaluation", "", f"Environment: {report['environment']}", "", f"Fixtures: {report['fixture_count']} (clean: {report['clean_fixture_count']}, positive: {report['positive_fixture_count']})", "", "## Metrics", "", "Metrics are scored only on valid, successfully analyzed fixtures with explicit ground truth. `raw` metrics count analyzer finding occurrences; `unified` metrics count unified evidence after same-analyzer deduplication. Expected additional and duplicate diagnostics are preserved but excluded from false-positive counts.", ""]
    for analyzer, metrics in report["metrics"].items():
        lines.append(f"### {analyzer.title()}")
        lines.append("")
        lines.append(f"Expected: {metrics['expected']}  ")
        lines.append(f"Raw predictions: {metrics['raw_predictions']}  ")
        lines.append(f"Scored predictions: {metrics['scored_predictions']}  ")
        lines.append(f"Expected additional: {metrics['expected_additional']}  ")
        lines.append(f"Unexpected additional: {metrics['unexpected_additional']}  ")
        lines.append(f"Precision: {metrics['precision'] if metrics['precision'] is not None else 'undefined'}  ")
        lines.append(f"Recall: {metrics['recall'] if metrics['recall'] is not None else 'undefined'}  ")
        lines.append(f"F1: {metrics['f1'] if metrics['f1'] is not None else 'undefined'}")
        lines.append("")
    lines.extend(["## Fixture Results", "", "| Fixture | Expected | Actual | Missing | Unexpected | Status |", "|---|---|---|---|---|---|"])
    for item in report["results"]:
        lines.append(f"| {item['fixture_id']} | {', '.join(item['expected_rules']) or 'clean'} | {', '.join(item['actual_rules']) or 'none'} | {', '.join(item['missing_rules']) or 'none'} | {', '.join(item['unexpected_rules']) or 'none'} | {item['unified_status']} |")
    lines.extend(["", "## Status and Coverage", "", f"Ruff statuses: {report['status_counts']['ruff']}", "", f"Bandit statuses: {report['status_counts']['bandit']}", "", f"Scanner reliability: {report['scanner_reliability']}", "", f"Bandit coverage totals: {report['bandit_coverage_totals']}", "", "Fixture classifications and observed diagnostic classifications are retained in JSON. Expected-invalid input is not included in detection-quality denominators; unsupported and incomplete scans are excluded rather than treated as clean.", "", "This is a deterministic synthetic baseline. It does not establish real-world recall or production false-positive rates. Bandit results must be interpreted with the active Python/Bandit compatibility state recorded in the fixture rows.", ""])
    markdown_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, markdown_path


if __name__ == "__main__":
    report = evaluate_fixtures()
    paths = write_report(report)
    print(json.dumps({"reports": [str(path) for path in paths], "metrics": report["metrics"]}, indent=2, sort_keys=True))
