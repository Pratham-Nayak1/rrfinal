import io
import json
import sys
from types import SimpleNamespace

import pytest

from reviewradar_analysis.bandit import BANDIT_VERSION, BanditAnalyzer, BanditFileResult, analyze_pull_request_bandit
from reviewradar_analysis.ruff import changed_lines_from_patch


def test_real_bandit_clean_source():
    result = BanditAnalyzer().analyze("clean.py", "def add(a, b):\n    return a + b\n")
    assert result.status == "completed"
    assert result.findings == ()


def test_real_bandit_detects_security_pattern_and_preserves_fields():
    source = "import pickle\npickle.loads(data)\n"
    result = BanditAnalyzer().analyze("src/security.py", source, "@@ -0,0 +1,2 @@\n+import pickle\n+pickle.loads(data)\n")
    assert result.status == "completed"
    finding = next(item for item in result.findings if item.test_id == "B301")
    assert finding.tool == "bandit"
    assert finding.version == BANDIT_VERSION
    assert finding.severity == "MEDIUM"
    assert finding.confidence == "HIGH"
    assert finding.path == "src/security.py"
    assert finding.start_line == 2
    assert finding.changed_line_status == "changed"


def test_bandit_multiple_findings_and_unchanged_attribution():
    source = "import pickle\npickle.loads(data)\n"
    patch = "@@ -1,2 +1,2 @@\n import pickle\n pickle.loads(data)\n"
    result = BanditAnalyzer().analyze("security.py", source, patch)
    assert result.status == "completed"
    assert result.findings
    assert all(item.changed_line_status == "unchanged" for item in result.findings)


def test_real_bandit_synthetic_child_output_limit_and_timeout():
    overflow_script = "import sys; sys.stdout.write('x' * 1000001); sys.stdout.flush(); sys.stderr.write('y' * 1000001); sys.stderr.flush()"
    overflow = BanditAnalyzer(executable=(sys.executable, "-c", overflow_script), timeout=3).analyze("overflow.py", "x = 1\n")
    assert overflow.status == "output_limit_exceeded"

    timeout_script = "import time; time.sleep(5)"
    timeout = BanditAnalyzer(executable=(sys.executable, "-c", timeout_script), timeout=0.2).analyze("timeout.py", "x = 1\n")
    assert timeout.status == "timed_out"


def test_bandit_rejects_unsafe_paths():
    analyzer = BanditAnalyzer()
    for path in ("../secret.py", "C:/secret.py", "src\\secret.py", "src/data.txt"):
        assert analyzer.analyze(path, "x = 1\n").status == "unsupported"


def test_bandit_uses_isolated_temporary_workspace_and_safe_arguments(monkeypatch):
    captured = {}

    class Process:
        stdin = None
        stdout = io.BytesIO(b'{"results": [], "errors": []}')
        stderr = io.BytesIO()
        returncode = 0

        def wait(self, timeout=None):
            return 0

        def kill(self):
            raise AssertionError("process should not be killed")

    def fake_popen(args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return Process()

    monkeypatch.setattr("reviewradar_analysis.bandit.subprocess.Popen", fake_popen)
    result = BanditAnalyzer(executable=(sys.executable, "-c", "pass")).analyze("src/example.py", "x = 1\n")
    assert result.status == "completed"
    assert captured["kwargs"]["shell"] is False
    assert captured["kwargs"]["stdin"] is not None
    assert "--configfile" not in captured["args"]
    assert "--ini" not in captured["args"]
    assert captured["kwargs"]["cwd"]


def test_bandit_malformed_output_is_not_clean(monkeypatch):
    class Process:
        stdin = None
        stdout = io.BytesIO(b"not-json")
        stderr = io.BytesIO()
        returncode = 1

        def wait(self, timeout=None):
            return 1

        def kill(self):
            pass

    monkeypatch.setattr("reviewradar_analysis.bandit.subprocess.Popen", lambda *args, **kwargs: Process())
    result = BanditAnalyzer(executable=(sys.executable, "-c", "pass")).analyze("example.py", "x = 1\n")
    assert result.status == "failed"


def test_bandit_invalid_source_error_is_not_clean(monkeypatch):
    class Process:
        stdin = None
        stdout = io.BytesIO(json.dumps({"results": [], "errors": [{"filename": "x.py", "reason": "syntax error"}]}).encode())
        stderr = io.BytesIO()
        returncode = 0

        def wait(self, timeout=None):
            return 0

        def kill(self):
            pass

    monkeypatch.setattr("reviewradar_analysis.bandit.subprocess.Popen", lambda *args, **kwargs: Process())
    result = BanditAnalyzer(executable=(sys.executable, "-c", "pass")).analyze("example.py", "x = 1\n")
    assert result.status == "failed"


def _fake_bandit_result(monkeypatch, payload):
    class Process:
        stdin = None
        stderr = io.BytesIO()
        returncode = 1

        def __init__(self, target):
            rendered = json.loads(json.dumps(payload))
            for item in rendered.get("results", []):
                if item.get("filename") == "__TARGET__":
                    item["filename"] = target
            self.stdout = io.BytesIO(json.dumps(rendered).encode())

        def wait(self, timeout=None):
            return self.returncode

        def kill(self):
            pass

    monkeypatch.setattr("reviewradar_analysis.bandit.subprocess.Popen", lambda args, **kwargs: Process(args[-1]))
    return BanditAnalyzer(executable=(sys.executable, "-c", "pass")).analyze


def test_bandit_rejects_mismatched_reported_filename(monkeypatch):
    analyze = _fake_bandit_result(monkeypatch, {"results": [{"filename": "C:\\other.py", "test_id": "B301", "test_name": "x", "issue_text": "x", "issue_severity": "MEDIUM", "issue_confidence": "HIGH", "line_number": 1, "line_range": [1]}], "errors": []})
    result = analyze("src/example.py", "x = 1\n")
    assert result.status == "failed"


def test_bandit_accepts_actual_target_and_rejects_invalid_values(monkeypatch):
    analyze = _fake_bandit_result(monkeypatch, {"results": [{"filename": "__TARGET__", "test_id": "B301", "test_name": "x", "issue_text": "x", "issue_severity": "MEDIUM", "issue_confidence": "HIGH", "line_number": 1, "line_range": [1]}], "errors": []})
    result = analyze("src/example.py", "x = 1\n")
    assert result.status == "completed"
    assert result.findings[0].end_line == 1

    analyze = _fake_bandit_result(monkeypatch, {"results": [{"filename": "__TARGET__", "test_id": "B301", "test_name": "x", "issue_text": "x", "issue_severity": "UNKNOWN", "issue_confidence": "HIGH", "line_number": 1, "line_range": [1]}], "errors": []})
    assert analyze("src/example.py", "x = 1\n").status == "failed"


@pytest.mark.parametrize("line_range", [None, [], "1", [0], [2, 1]])
def test_bandit_malformed_line_range_does_not_fabricate_end_line(monkeypatch, line_range):
    item = {"filename": "__TARGET__", "test_id": "B301", "test_name": "x", "issue_text": "x", "issue_severity": "MEDIUM", "issue_confidence": "HIGH", "line_number": 2}
    if line_range is not None:
        item["line_range"] = line_range
    analyze = _fake_bandit_result(monkeypatch, {"results": [item], "errors": []})
    result = analyze("src/example.py", "x = 1\ny = 2\n")
    assert result.status == "completed"
    assert result.findings[0].end_line is None


def test_bandit_file_cap_is_explicit_and_not_clean():
    class Analyzer:
        def analyze(self, path, source, patch):
            return BanditFileResult(path, "completed")

    files = tuple(SimpleNamespace(filename=f"file{i}.py", status="modified", patch=None) for i in range(51))
    detail = SimpleNamespace(files=files, pull_request=SimpleNamespace(owner="org", repository="repo", number=1, head_sha="head"))
    service = SimpleNamespace(get_pull_request_file_content=lambda owner, repo, number, path, ref: SimpleNamespace(path=path, content="x = 1\n", status="complete"))
    result = analyze_pull_request_bandit(service, detail, Analyzer())
    assert result.status == "partial"
    assert result.eligible_files == 51
    assert result.attempted_files == 50
    assert result.analyzed_files == 50
    assert result.failed_files == 0
    assert result.skipped_files == 1
    assert result.truncated is True
    assert result.skipped_paths == ("file50.py",)


def test_bandit_file_cap_allows_exact_limit_to_complete():
    class Analyzer:
        def analyze(self, path, source, patch):
            return BanditFileResult(path, "completed")

    files = tuple(SimpleNamespace(filename=f"file{i}.py", status="modified", patch=None) for i in range(50))
    detail = SimpleNamespace(files=files, pull_request=SimpleNamespace(owner="org", repository="repo", number=1, head_sha="head"))
    service = SimpleNamespace(get_pull_request_file_content=lambda owner, repo, number, path, ref: SimpleNamespace(path=path, content="x = 1\n", status="complete"))
    result = analyze_pull_request_bandit(service, detail, Analyzer())
    assert result.status == "completed"
    assert result.eligible_files == result.attempted_files == result.analyzed_files == 50
    assert result.failed_files == 0
    assert result.skipped_files == 0


def test_bandit_counts_failed_source_as_attempted_not_analyzed():
    class Analyzer:
        def analyze(self, path, source, patch):
            return BanditFileResult(path, "completed")

    files = (SimpleNamespace(filename="good.py", status="modified", patch=None), SimpleNamespace(filename="missing.py", status="modified", patch=None))
    detail = SimpleNamespace(files=files, pull_request=SimpleNamespace(owner="org", repository="repo", number=1, head_sha="head"))

    def retrieve(owner, repo, number, path, ref):
        if path == "missing.py":
            from reviewradar_github.errors import GitHubAPIError
            raise GitHubAPIError("not_found", "source unavailable")
        return SimpleNamespace(path=path, content="x = 1\n", status="complete")

    result = analyze_pull_request_bandit(SimpleNamespace(get_pull_request_file_content=retrieve), detail, Analyzer())
    assert result.status == "partial"
    assert (result.eligible_files, result.attempted_files, result.analyzed_files, result.failed_files, result.skipped_files) == (2, 2, 1, 1, 0)


def test_bandit_count_invariant_holds_for_truncation():
    class Analyzer:
        def analyze(self, path, source, patch):
            return BanditFileResult(path, "failed" if path == "file1.py" else "completed")

    files = tuple(SimpleNamespace(filename=f"file{i}.py", status="modified", patch=None) for i in range(51))
    detail = SimpleNamespace(files=files, pull_request=SimpleNamespace(owner="org", repository="repo", number=1, head_sha="head"))
    service = SimpleNamespace(get_pull_request_file_content=lambda owner, repo, number, path, ref: SimpleNamespace(path=path, content="x = 1\n", status="complete"))
    result = analyze_pull_request_bandit(service, detail, Analyzer())
    assert result.eligible_files == result.analyzed_files + result.failed_files + result.skipped_files
    assert result.attempted_files == result.analyzed_files + result.failed_files
    assert result.status == "partial"


def test_bandit_missing_or_mismatched_version_is_explicit(monkeypatch):
    monkeypatch.setattr("reviewradar_analysis.bandit.importlib.metadata.version", lambda name: "9.9.9")
    mismatch = BanditAnalyzer().analyze("example.py", "x = 1\n")
    assert mismatch.status == "bandit_version_mismatch"

    def missing(name):
        raise __import__("importlib").metadata.PackageNotFoundError

    monkeypatch.setattr("reviewradar_analysis.bandit.importlib.metadata.version", missing)
    unavailable = BanditAnalyzer().analyze("example.py", "x = 1\n")
    assert unavailable.status == "bandit_unavailable"
