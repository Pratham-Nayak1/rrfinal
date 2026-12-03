from reviewradar_ai.benchmark import run_benchmark, write_benchmark_report


def test_offline_benchmark_is_deterministic_and_not_ai_quality_claim():
    first = run_benchmark()
    second = run_benchmark()
    assert first == second
    assert first["benchmark_type"] == "deterministic_contract_security"
    assert first["case_count"] == 16
    assert first["passed_cases"] == 16
    assert first["failed_cases"] == 0
    assert first["ai_quality_established"] is False
    assert first["prompt_injection_cases"] == 1
    assert first["incomplete_context_cases"] == 1


def test_benchmark_json_and_markdown_reports_are_repeatable(tmp_path):
    first = write_benchmark_report(run_benchmark(), tmp_path / "first")
    second = write_benchmark_report(run_benchmark(), tmp_path / "second")
    assert first[0].read_text(encoding="utf-8") == second[0].read_text(encoding="utf-8")
    assert first[1].read_text(encoding="utf-8") == second[1].read_text(encoding="utf-8")
