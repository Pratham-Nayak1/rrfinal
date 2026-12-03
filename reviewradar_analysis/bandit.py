"""Run Bandit against complete retrieved Python source in an isolated workspace."""

from __future__ import annotations

import importlib.metadata
import json
import os
from pathlib import PurePosixPath
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from reviewradar_github.errors import GitHubAPIError
from reviewradar_github.models import PullRequestDetail

BANDIT_VERSION = "1.9.2"
MAX_BANDIT_OUTPUT_BYTES = 1_000_000
BANDIT_READER_CHUNK_BYTES = 8_192
MAX_BANDIT_FILES = 50
VALID_BANDIT_SEVERITIES = frozenset({"LOW", "MEDIUM", "HIGH", "UNDEFINED"})
VALID_BANDIT_CONFIDENCES = frozenset({"LOW", "MEDIUM", "HIGH", "UNDEFINED"})


@dataclass(frozen=True)
class BanditFinding:
    tool: str
    version: str
    test_id: str
    test_name: str
    message: str
    severity: str
    confidence: str
    path: str
    start_line: int | None
    end_line: int | None
    start_column: int | None
    end_column: int | None
    evidence: str | None
    changed_line_status: str


@dataclass(frozen=True)
class BanditFileResult:
    path: str
    status: str
    findings: tuple[BanditFinding, ...] = ()
    message: str | None = None


@dataclass(frozen=True)
class BanditReview:
    status: str
    findings: tuple[BanditFinding, ...] = ()
    files: tuple[BanditFileResult, ...] = ()
    eligible_files: int = 0
    attempted_files: int = 0
    analyzed_files: int = 0
    failed_files: int = 0
    skipped_files: int = 0
    skipped_paths: tuple[str, ...] = ()
    truncated: bool = False


def _safe_relative_path(path: str) -> tuple[str, ...] | None:
    if not isinstance(path, str) or not path or "\\" in path or path.startswith("/"):
        return None
    parsed = PurePosixPath(path)
    parts = parsed.parts
    if not parts or any(part in {"", ".", ".."} for part in parts) or any(":" in part for part in parts):
        return None
    if not parts[-1].lower().endswith(".py"):
        return None
    return parts


class BanditAnalyzer:
    def __init__(self, executable: str | tuple[str, ...] | None = None, timeout: float = 10.0) -> None:
        self.executable = executable
        self.timeout = timeout

    def analyze(self, path: str, source: str, patch: str | None = None) -> BanditFileResult:
        parts = _safe_relative_path(path)
        if parts is None:
            return BanditFileResult(path, "unsupported", message="Bandit source path is invalid.")
        command, version_error = self._resolve_command()
        if version_error is not None:
            return BanditFileResult(path, version_error[0], message=version_error[1])
        changed = self._changed_lines(patch)
        with tempfile.TemporaryDirectory(prefix="reviewradar-bandit-") as workspace:
            root = Path(workspace).resolve()
            target = (root.joinpath(*parts)).resolve()
            try:
                target.relative_to(root)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(source, encoding="utf-8", newline="")
            except (OSError, ValueError):
                return BanditFileResult(path, "failed", message="Bandit temporary source workspace could not be prepared.")
            result = self._run(command, target, root)
            if result[0] is not None:
                return BanditFileResult(path, result[0], message=result[1])
            payload = result[2]
        if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
            return BanditFileResult(path, "failed", message="Bandit returned an unexpected JSON response.")
        if payload.get("errors"):
            return BanditFileResult(path, "failed", message="Bandit reported a source or scanner error.")
        findings: list[BanditFinding] = []
        lines = source.splitlines()
        for item in payload["results"]:
            if not isinstance(item, dict):
                return BanditFileResult(path, "failed", message="Bandit returned a malformed finding.")
            reported_filename = item.get("filename")
            if not isinstance(reported_filename, str) or not self._matches_target(reported_filename, target):
                return BanditFileResult(path, "failed", message="Bandit returned a finding for an unexpected file.")
            test_id = item.get("test_id")
            test_name = item.get("test_name")
            message = item.get("issue_text")
            severity = item.get("issue_severity")
            confidence = item.get("issue_confidence")
            line = item.get("line_number")
            line_range = item.get("line_range")
            if not all(isinstance(value, str) and value for value in (test_id, test_name, message, severity, confidence)) or severity not in VALID_BANDIT_SEVERITIES or confidence not in VALID_BANDIT_CONFIDENCES or not isinstance(line, int) or line <= 0:
                return BanditFileResult(path, "failed", message="Bandit returned a malformed finding.")
            end_line = None
            if isinstance(line_range, list) and line_range and all(isinstance(value, int) and value > 0 for value in line_range) and line_range[0] == line and line_range == sorted(line_range):
                end_line = max(line_range)
            start_column = item.get("col_offset")
            end_column = item.get("end_col_offset")
            start_column = start_column + 1 if isinstance(start_column, int) and start_column >= 0 else None
            end_column = end_column + 1 if isinstance(end_column, int) and end_column >= 0 else None
            evidence = lines[line - 1][:400] if line <= len(lines) else None
            status = "unknown" if changed is None else "changed" if line in changed else "unchanged"
            findings.append(BanditFinding("bandit", BANDIT_VERSION, test_id, test_name, message, severity, confidence, path, line, end_line, start_column, end_column, evidence, status))
        return BanditFileResult(path, "completed", tuple(findings))

    @staticmethod
    def _matches_target(reported: str, target: Path) -> bool:
        if not os.path.isabs(reported) or any(part in {".", ".."} for part in reported.replace("/", "\\").split("\\")):
            return False
        return os.path.normcase(os.path.normpath(reported)) == os.path.normcase(os.path.normpath(str(target)))

    def _run(self, command: list[str], target: Path, workspace: Path) -> tuple[str | None, str | None, dict[str, Any] | None]:
        args = [*command, "-q", "-f", "json", str(target)]
        try:
            process = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=False, cwd=str(workspace), env=self._environment())
        except FileNotFoundError:
            return "bandit_unavailable", f"Pinned Bandit {BANDIT_VERSION} is not available in the active Python environment.", None
        except OSError:
            return "failed", "Bandit could not be started.", None

        stdout_buffer = bytearray()
        stderr_buffer = bytearray()
        lock = threading.Lock()
        overflow = threading.Event()

        def read_stream(stream: Any, buffer: bytearray) -> None:
            try:
                while True:
                    chunk = stream.read(BANDIT_READER_CHUNK_BYTES)
                    if not chunk:
                        return
                    with lock:
                        if len(stdout_buffer) + len(stderr_buffer) + len(chunk) > MAX_BANDIT_OUTPUT_BYTES:
                            overflow.set()
                            try:
                                process.kill()
                            except OSError:
                                pass
                            return
                        buffer.extend(chunk)
            except (OSError, ValueError):
                return

        readers = [threading.Thread(target=read_stream, args=(process.stdout, stdout_buffer), daemon=True), threading.Thread(target=read_stream, args=(process.stderr, stderr_buffer), daemon=True)]
        for reader in readers:
            reader.start()
        timed_out = False
        try:
            process.wait(timeout=self.timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                process.kill()
            except OSError:
                pass
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                return "failed", "Bandit process could not be reaped after timeout.", None
        finally:
            for reader in readers:
                reader.join(timeout=1)
            for stream in (process.stdout, process.stderr):
                try:
                    if stream is not None:
                        stream.close()
                except (OSError, ValueError):
                    pass
        if timed_out:
            return "timed_out", "Bandit exceeded the per-file time limit.", None
        if overflow.is_set():
            return "output_limit_exceeded", "Bandit exceeded the combined output limit.", None
        try:
            text = bytes(stdout_buffer).decode("utf-8")
            payload = json.loads(text or "")
        except (UnicodeDecodeError, json.JSONDecodeError):
            return "failed", "Bandit returned malformed JSON.", None
        if not isinstance(payload, dict):
            return "failed", "Bandit returned malformed JSON.", None
        return None, None, payload

    @staticmethod
    def _environment() -> dict[str, str]:
        allowed = {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "LANG", "LC_ALL", "PYTHONPATH"}
        env = {key: value for key, value in os.environ.items() if key in allowed}
        # Ensure PYTHONPATH includes user site-packages for bandit discovery
        if "PYTHONPATH" not in env:
            import site
            user_site = site.getusersitepackages()
            if user_site:
                env["PYTHONPATH"] = user_site
        return env

    def _resolve_command(self) -> tuple[list[str], tuple[str, str] | None]:
        if self.executable is not None:
            return ([self.executable] if isinstance(self.executable, str) else list(self.executable)), None
        try:
            version = importlib.metadata.version("bandit")
        except importlib.metadata.PackageNotFoundError:
            return [], ("bandit_unavailable", f"Pinned Bandit {BANDIT_VERSION} is not installed in the active Python environment.")
        if version != BANDIT_VERSION:
            return [], ("bandit_version_mismatch", f"ReviewRadar requires Bandit {BANDIT_VERSION}, but the active environment has Bandit {version}.")
        return [sys.executable, "-m", "bandit"], None

    @staticmethod
    def _changed_lines(patch: str | None) -> set[int] | None:
        from .ruff import changed_lines_from_patch

        return changed_lines_from_patch(patch)


def analyze_pull_request_bandit(service: Any, detail: PullRequestDetail, analyzer: BanditAnalyzer | None = None) -> BanditReview:
    analyzer = analyzer or BanditAnalyzer()
    candidates = [item for item in detail.files if item.status != "removed" and item.filename.lower().endswith(".py")]
    if not candidates:
        return BanditReview("no_supported_python", eligible_files=0)
    results: list[BanditFileResult] = []
    for item in candidates[:MAX_BANDIT_FILES]:
        try:
            source = service.get_pull_request_file_content(detail.pull_request.owner, detail.pull_request.repository, detail.pull_request.number, item.filename, detail.pull_request.head_sha)
            if getattr(source, "status", None) != "complete" or source.path != item.filename:
                results.append(BanditFileResult(item.filename, "source_incomplete", message="Complete source was not available for analysis."))
            else:
                results.append(analyzer.analyze(source.path, source.content, item.patch))
        except GitHubAPIError as exc:
            results.append(BanditFileResult(item.filename, f"source_{exc.kind}", message="Source could not be retrieved for analysis."))
    findings = tuple(finding for result in results for finding in result.findings)
    statuses = {result.status for result in results}
    skipped_paths = tuple(item.filename for item in candidates[MAX_BANDIT_FILES:])
    truncated = bool(skipped_paths)
    if truncated:
        status = "partial"
    elif statuses == {"completed"}:
        status = "completed"
    elif findings:
        status = "partial"
    else:
        status = next(iter(statuses)) if len(statuses) == 1 else "partial"
    attempted_files = len(results)
    analyzed_files = sum(result.status == "completed" for result in results)
    failed_files = attempted_files - analyzed_files
    return BanditReview(status, findings, tuple(results), len(candidates), attempted_files, analyzed_files, failed_files, len(skipped_paths), skipped_paths, truncated)
