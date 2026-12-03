import json
import io
import sys
import pytest

from reviewradar_github.client import GitHubClient
from reviewradar_github.config import GitHubConfig
from reviewradar_github.errors import GitHubAPIError
from reviewradar_analysis.ruff import RuffAnalyzer, changed_lines_from_patch


class FakeProcess:
    def __init__(self, payload, returncode=0, stderr=b"", timeout=False):
        self.stdout = io.BytesIO(json.dumps(payload).encode() if isinstance(payload, (list, dict)) else payload)
        self.stderr = io.BytesIO(stderr)
        self.stdin = io.BytesIO()
        self.returncode = returncode
        self.killed = False
        self.timeout = timeout

    def wait(self, timeout=None):
        if self.timeout and not self.killed:
            import subprocess
            raise subprocess.TimeoutExpired("ruff", timeout)
        return self.returncode

    def kill(self):
        self.killed = True


def test_changed_line_attribution_is_conservative():
    patch = "@@ -1,2 +1,3 @@\n line\n+new\n line\n"
    assert changed_lines_from_patch(patch) == {2}
    assert changed_lines_from_patch(None) is None


@pytest.mark.parametrize(
    "patch",
    [
        "@@ -0,1 +1,1 @@\n-old\n+new\n",
        "@@ -1,1 +0,1 @@\n-old\n+new\n",
    ],
)
def test_zero_based_nonempty_hunk_start_is_unknown(patch):
    assert changed_lines_from_patch(patch) is None


def test_zero_based_empty_range_and_insert_delete_hunks_are_valid():
    assert changed_lines_from_patch("@@ -0,0 +1,1 @@\n+added\n") == {1}
    assert changed_lines_from_patch("@@ -1,1 +0,0 @@\n-removed\n") == set()


def test_real_synthetic_child_clean_and_findings():
    clean_script = "import sys; sys.stdin.buffer.read(); sys.stdout.write('[]')"
    clean = RuffAnalyzer(executable=(sys.executable, "-c", clean_script)).analyze("clean.py", "def add(a, b):\n    return a + b\n")
    assert clean.status == "completed"
    assert clean.findings == ()

    finding_script = "import sys, json; sys.stdin.buffer.read(); sys.stdout.write(json.dumps([{'code':'F821','message':'undefined name','location':{'row':2,'column':1}}])); sys.exit(1)"
    finding = RuffAnalyzer(executable=(sys.executable, "-c", finding_script)).analyze("finding.py", "def f():\n    return missing\n")
    assert finding.status == "completed"
    assert finding.findings[0].rule == "F821"


def test_real_synthetic_child_output_limit_and_timeout():
    overflow_script = "import sys; sys.stdout.write('x' * 1000001); sys.stdout.flush(); sys.stderr.write('y' * 1000001); sys.stderr.flush()"
    overflow = RuffAnalyzer(executable=(sys.executable, "-c", overflow_script), timeout=3).analyze("overflow.py", "x = 1\n")
    assert overflow.status == "output_limit_exceeded"

    timeout_script = "import time; time.sleep(5)"
    timeout = RuffAnalyzer(executable=(sys.executable, "-c", timeout_script), timeout=0.2).analyze("timeout.py", "x = 1\n")
    assert timeout.status == "timed_out"


def test_ruff_uses_stdin_and_returns_finding(monkeypatch):
    process = FakeProcess([{"code": "F401", "message": "unused import", "location": {"row": 2, "column": 1}, "end_location": {"row": 2, "column": 8}}])
    captured = {}

    def fake_popen(args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return process

    monkeypatch.setattr("reviewradar_analysis.ruff.subprocess.Popen", fake_popen)
    result = RuffAnalyzer().analyze("src/example.py", "import os\nimport unused\n", "@@ -0,0 +1,2 @@\n+import os\n+import unused\n")
    assert result.status == "completed"
    assert result.findings[0].changed_line_status == "changed"
    assert captured["kwargs"]["shell"] is False
    # Verify stdin filename is passed
    assert "--stdin-filename" in captured["args"]
    assert "src/example.py" in captured["args"]
    # Last arg should be "-" for stdin
    assert captured["args"][-1] == "-"


def test_ruff_clean_result(monkeypatch):
    monkeypatch.setattr("reviewradar_analysis.ruff.subprocess.Popen", lambda *args, **kwargs: FakeProcess([]))
    result = RuffAnalyzer().analyze("example.py", "x = 1\n")
    assert result.status == "completed"
    assert result.findings == ()


def test_valid_json_is_processed_even_with_nonzero_exit(monkeypatch):
    payload = [{"code": "F401", "message": "unused import", "location": {"row": 1, "column": 1}}]
    monkeypatch.setattr("reviewradar_analysis.ruff.subprocess.Popen", lambda *args, **kwargs: FakeProcess(payload, returncode=1))
    result = RuffAnalyzer().analyze("example.py", "import os\n")
    assert result.status == "completed"
    assert len(result.findings) == 1


def test_ruff_malformed_output_is_controlled(monkeypatch):
    monkeypatch.setattr("reviewradar_analysis.ruff.subprocess.Popen", lambda *args, **kwargs: FakeProcess(b"not-json"))
    assert RuffAnalyzer().analyze("example.py", "x = 1\n").status == "failed"


def test_ruff_unavailable_is_controlled(monkeypatch):
    def missing(*args, **kwargs):
        raise FileNotFoundError

    monkeypatch.setattr("reviewradar_analysis.ruff.subprocess.Popen", missing)
    result = RuffAnalyzer().analyze("example.py", "x = 1\n")
    assert result.status == "ruff_unavailable"


def test_contents_source_is_decoded_at_requested_revision():
    class Response:
        status_code = 200
        headers = {}
        closed = False

        def iter_content(self, chunk_size=8192):
            yield json.dumps({"type": "file", "path": "src/example.py", "sha": "abc", "size": 6, "encoding": "base64", "content": "eCA9IDEK"}).encode()

        def close(self):
            self.closed = True

    class Session:
        def __init__(self):
            self.calls = []

        def request(self, method, url, **kwargs):
            self.calls.append((method, url, kwargs))
            return Response()

    session = Session()
    client = GitHubClient(GitHubConfig(None, None, None, None, api_base_url="https://api.github.test", trusted_api_hosts=("api.github.test",)), session=session)
    client.tokens.get = lambda installation_id: "test-token"
    result = client.get_file_content(456, "org", "repo", "src/example.py", "head-sha")
    assert result.content == "x = 1\n"
    assert result.repository_owner == "org"
    assert result.repository_name == "repo"
    assert result.requested_ref == "head-sha"
    assert result.sha == "abc"
    assert result.verified_commit_provenance is False
    assert "ref=head-sha" in session.calls[0][1] or session.calls[0][2]["params"] == {"ref": "head-sha"}
    assert Response.closed is False


def test_contents_source_rejects_unsafe_file_paths():
    client = GitHubClient(GitHubConfig(None, None, None, None))
    client.tokens.get = lambda installation_id: "test-token"
    with pytest.raises(GitHubAPIError):
        client.get_file_content(456, "org", "repo", "../secret.py", "head-sha")


def test_contents_source_rejects_mismatched_path_and_invalid_base64():
    class Response:
        status_code = 200
        headers = {}

        def __init__(self, payload):
            self.payload = payload
            self.closed = False

        def iter_content(self, chunk_size=8192):
            yield json.dumps(self.payload).encode()

        def close(self):
            self.closed = True

    class Session:
        def __init__(self, payload):
            self.response = Response(payload)

        def request(self, method, url, **kwargs):
            return self.response

    for payload in (
        {"type": "file", "path": "other.py", "sha": "abc", "size": 0, "encoding": "base64", "content": ""},
        {"type": "file", "path": "example.py", "sha": "abc", "size": 1, "encoding": "base64", "content": "%%%"},
    ):
        client = GitHubClient(GitHubConfig(None, None, None, None), session=Session(payload))
        client.tokens.get = lambda installation_id: "test-token"
        with pytest.raises(GitHubAPIError):
            client.get_file_content(456, "org", "repo", "example.py", "head-sha")


def test_ruff_output_overflow_terminates_process(monkeypatch):
    process = FakeProcess(b"x" * 1_000_001)
    monkeypatch.setattr("reviewradar_analysis.ruff.subprocess.Popen", lambda *args, **kwargs: process)
    result = RuffAnalyzer().analyze("example.py", "x = 1\n")
    assert result.status == "output_limit_exceeded"
    assert process.killed is True


def test_ruff_timeout_terminates_process(monkeypatch):
    process = FakeProcess([], timeout=True)
    monkeypatch.setattr("reviewradar_analysis.ruff.subprocess.Popen", lambda *args, **kwargs: process)
    result = RuffAnalyzer(timeout=0.01).analyze("example.py", "x = 1\n")
    assert result.status == "timed_out"
    assert process.killed is True


def test_streaming_source_failure_is_categorized_and_closed():
    import requests

    class Response:
        status_code = 200
        headers = {}
        closed = False

        def iter_content(self, chunk_size=8192):
            yield b"{\"type\":"
            raise requests.exceptions.ConnectionError("connection reset")

        def close(self):
            self.closed = True

    class Session:
        def request(self, method, url, **kwargs):
            self.response = Response()
            return self.response

    session = Session()
    client = GitHubClient(GitHubConfig(None, None, None, None), session=session)
    client.tokens.get = lambda installation_id: "test-token"
    with pytest.raises(GitHubAPIError) as error:
        client.get_file_content(456, "org", "repo", "example.py", "head-sha")
    assert error.value.kind == "network"
    assert session.response.closed is True


@pytest.mark.parametrize(
    ("patch", "expected"),
    [
        ("@@ -1,3 +1,2 @@\n context\n+added\n", None),
        ("@@ -1,1 +1,1 @@\n context\n+extra\n", None),
        ("@@ -0,0 +1,1 @@\n+added", {1}),
    ],
)
def test_diff_attribution_validates_hunks(patch, expected):
    assert changed_lines_from_patch(patch) == expected


def test_diff_attribution_handles_multiple_hunks_and_context():
    patch = "@@ -1,1 +1,2 @@\n context\n+first\n@@ -8,1 +8,2 @@\n-old\n+new\n+last\n"
    assert changed_lines_from_patch(patch) == {2, 8, 9}
