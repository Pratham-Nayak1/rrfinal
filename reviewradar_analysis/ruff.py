"""Run Ruff against complete, authenticated source retrieved at a PR head SHA."""

from __future__ import annotations

import json
import importlib.metadata
import os
import re
import subprocess
import sys
import threading
from dataclasses import dataclass
from typing import Any

from reviewradar_github.errors import GitHubAPIError
from reviewradar_github.models import ChangedFile, PullRequestDetail

RUFF_SELECT = "E4,E7,E9,F,I,UP,B,SIM"
MAX_RUFF_OUTPUT_BYTES = 1_000_000
MAX_RUFF_OUTPUT_CHARS = MAX_RUFF_OUTPUT_BYTES
MAX_RUFF_FILES = 50
RUFF_READER_CHUNK_BYTES = 8_192
_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


@dataclass(frozen=True)
class RuffFinding:
    tool: str
    rule: str
    description: str
    severity: str
    path: str
    start_line: int | None
    start_column: int | None
    end_line: int | None
    end_column: int | None
    message: str
    evidence: str | None
    changed_line_status: str


@dataclass(frozen=True)
class RuffFileResult:
    path: str
    status: str
    findings: tuple[RuffFinding, ...] = ()
    message: str | None = None


@dataclass(frozen=True)
class RuffReview:
    status: str
    findings: tuple[RuffFinding, ...] = ()
    files: tuple[RuffFileResult, ...] = ()


def changed_lines_from_patch(patch: str | None) -> set[int] | None:
    if not patch:
        return None
    changed: set[int] = set()
    old_line = new_line = old_remaining = new_remaining = None
    saw_hunk = False

    def finish_hunk() -> bool:
        return old_remaining == 0 and new_remaining == 0

    for raw in patch.splitlines():
        if raw.startswith("@@"):
            match = _HUNK_RE.match(raw)
            if match is None or (saw_hunk and not finish_hunk()):
                return None
            old_line = int(match.group(1))
            old_remaining = int(match.group(2) or "1")
            new_line = int(match.group(3))
            new_remaining = int(match.group(4) or "1")
            if (old_line == 0 and old_remaining > 0) or (new_line == 0 and new_remaining > 0):
                return None
            if old_remaining == 0 and old_line != 0:
                return None
            if new_remaining == 0 and new_line != 0:
                return None
            saw_hunk = True
            continue
        if not saw_hunk:
            continue
        if raw == r"\ No newline at end of file":
            continue
        if old_line is None or new_line is None or old_remaining is None or new_remaining is None:
            return None
        if raw.startswith("+"):
            if new_remaining <= 0:
                return None
            changed.add(new_line)
            new_line += 1
            new_remaining -= 1
        elif raw.startswith("-"):
            if old_remaining <= 0:
                return None
            old_line += 1
            old_remaining -= 1
        elif raw.startswith(" "):
            if old_remaining <= 0 or new_remaining <= 0:
                return None
            old_line += 1
            new_line += 1
            old_remaining -= 1
            new_remaining -= 1
        else:
            return None
    return changed if saw_hunk and finish_hunk() else None


def _severity(rule: str) -> str:
    if rule == "SYNTAX" or rule.startswith(("F", "E9")):
        return "high"
    if rule.startswith(("E", "B", "W")):
        return "medium"
    return "low"


class RuffAnalyzer:
    def __init__(self, executable: str | tuple[str, ...] | None = None, timeout: float = 10.0) -> None:
        self.executable = executable
        self.timeout = timeout

    def analyze(self, path: str, source: str, patch: str | None = None) -> RuffFileResult:
        command, version_error = self._resolve_command()
        if version_error is not None:
            return RuffFileResult(path, version_error[0], message=version_error[1])
        args = [*command, "check", "--output-format", "json", "--select", RUFF_SELECT, "--stdin-filename", path, "-"]
        try:
            process = subprocess.Popen(
                args,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
                cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                env=self._environment(),
            )
        except FileNotFoundError:
            return RuffFileResult(path, "ruff_unavailable", message="Ruff is not installed or is not available on PATH.")
        except OSError:
            return RuffFileResult(path, "failed", message="Ruff could not be started.")

        stdout_buffer = bytearray()
        stderr_buffer = bytearray()
        output_lock = threading.Lock()
        overflow = threading.Event()

        def read_stream(stream: Any, buffer: bytearray) -> None:
            try:
                while True:
                    chunk = stream.read(RUFF_READER_CHUNK_BYTES)
                    if not chunk:
                        return
                    with output_lock:
                        if len(stdout_buffer) + len(stderr_buffer) + len(chunk) > MAX_RUFF_OUTPUT_BYTES:
                            overflow.set()
                            try:
                                process.kill()
                            except OSError:
                                pass
                            return
                        buffer.extend(chunk)
            except (OSError, ValueError):
                return

        readers = [
            threading.Thread(target=read_stream, args=(process.stdout, stdout_buffer), daemon=True),
            threading.Thread(target=read_stream, args=(process.stderr, stderr_buffer), daemon=True),
        ]
        for reader in readers:
            reader.start()

        def write_input() -> None:
            try:
                assert process.stdin is not None
                payload = source.encode("utf-8")
                for offset in range(0, len(payload), RUFF_READER_CHUNK_BYTES):
                    process.stdin.write(payload[offset : offset + RUFF_READER_CHUNK_BYTES])
                process.stdin.close()
            except (BrokenPipeError, OSError, ValueError):
                try:
                    if process.stdin is not None:
                        process.stdin.close()
                except (OSError, ValueError):
                    pass

        writer = threading.Thread(target=write_input, daemon=True)
        writer.start()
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
                return RuffFileResult(path, "failed", message="Ruff process could not be reaped after timeout.")
        finally:
            try:
                if process.stdin is not None:
                    process.stdin.close()
            except (OSError, ValueError):
                pass
            writer.join(timeout=1)
            for reader in readers:
                reader.join(timeout=1)
            for stream in (process.stdout, process.stderr):
                try:
                    if stream is not None:
                        stream.close()
                except (OSError, ValueError):
                    pass

        if timed_out:
            return RuffFileResult(path, "timed_out", message="Ruff exceeded the per-file time limit.")
        if overflow.is_set():
            return RuffFileResult(path, "output_limit_exceeded", message="Ruff exceeded the combined output limit.")
        try:
            stdout = bytes(stdout_buffer).decode("utf-8")
        except UnicodeDecodeError:
            return RuffFileResult(path, "failed", message="Ruff returned non-UTF-8 output.")
        if process.returncode != 0 and not stdout.strip():
            return RuffFileResult(path, "failed", message="Ruff process failed without returning findings.")
        try:
            payload = json.loads(stdout or "[]")
        except json.JSONDecodeError:
            return RuffFileResult(path, "failed", message="Ruff returned malformed JSON.")
        if not isinstance(payload, list):
            return RuffFileResult(path, "failed", message="Ruff returned an unexpected result.")
        changed = changed_lines_from_patch(patch)
        findings: list[RuffFinding] = []
        for item in payload:
            if not isinstance(item, dict) or not isinstance(item.get("message"), str):
                return RuffFileResult(path, "failed", message="Ruff returned a malformed finding.")
            code = item.get("code")
            if code is None and item["message"].startswith("SyntaxError:"):
                code = "SYNTAX"
            if not isinstance(code, str):
                return RuffFileResult(path, "failed", message="Ruff returned a malformed finding.")
            location = item.get("location") if isinstance(item.get("location"), dict) else {}
            end = item.get("end_location") if isinstance(item.get("end_location"), dict) else {}
            line = location.get("row") if isinstance(location.get("row"), int) else None
            status = "unknown" if changed is None or line is None else "changed" if line in changed else "unchanged"
            evidence = None
            if line is not None:
                lines = source.splitlines()
                if 1 <= line <= len(lines):
                    evidence = lines[line - 1][:400]
            findings.append(RuffFinding("ruff", code, item["message"], _severity(code), path, line, location.get("column") if isinstance(location.get("column"), int) else None, end.get("row") if isinstance(end.get("row"), int) else None, end.get("column") if isinstance(end.get("column"), int) else None, item["message"], evidence, status))
        return RuffFileResult(path, "completed", tuple(findings))

    @staticmethod
    def _environment() -> dict[str, str]:
        allowed = {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "LANG", "LC_ALL", "PYTHONPATH"}
        env = {key: value for key, value in os.environ.items() if key in allowed}
        # Ensure PYTHONPATH includes user site-packages for ruff discovery
        if "PYTHONPATH" not in env:
            import site
            user_site = site.getusersitepackages()
            if user_site:
                env["PYTHONPATH"] = user_site
        # Ensure user Scripts directory is in PATH for ruff executable discovery
        if sys.platform == "win32":
            import site
            user_scripts = os.path.join(os.path.dirname(site.getusersitepackages()), "Scripts")
            if os.path.isdir(user_scripts):
                current_path = env.get("PATH", "")
                if user_scripts not in current_path:
                    env["PATH"] = user_scripts + os.pathsep + current_path
        return env

    def _resolve_command(self) -> tuple[list[str], tuple[str, str] | None]:
        if self.executable is not None:
            command = [self.executable] if isinstance(self.executable, str) else list(self.executable)
            return command, None
        try:
            version = importlib.metadata.version("ruff")
        except importlib.metadata.PackageNotFoundError:
            return [], ("ruff_unavailable", "Pinned Ruff 0.8.6 is not installed in the active Python environment.")
        if version != "0.8.6":
            return [], ("ruff_version_mismatch", f"ReviewRadar requires Ruff 0.8.6, but the active environment has Ruff {version}.")
        # On Windows, prefer the ruff.exe binary in user Scripts directory to avoid PATH issues with python -m ruff
        if sys.platform == "win32":
            import site
            user_site = site.getusersitepackages()
            user_scripts = os.path.join(os.path.dirname(user_site), "Scripts")
            ruff_exe = os.path.join(user_scripts, "ruff.exe")
            if os.path.isfile(ruff_exe):
                return [ruff_exe], None
        # Fallback to 'ruff' on PATH (works with venv activation) or python -m ruff
        return ["ruff"], None


def analyze_pull_request(service: Any, detail: PullRequestDetail, analyzer: RuffAnalyzer | None = None) -> RuffReview:
    analyzer = analyzer or RuffAnalyzer()
    candidates = [item for item in detail.files if item.status != "removed" and item.filename.lower().endswith(".py")]
    if not candidates:
        return RuffReview("no_supported_python")
    results: list[RuffFileResult] = []
    for item in candidates[:MAX_RUFF_FILES]:
        try:
            source = service.get_pull_request_file_content(detail.pull_request.owner, detail.pull_request.repository, detail.pull_request.number, item.filename, detail.pull_request.head_sha)
            results.append(analyzer.analyze(source.path, source.content, item.patch))
        except GitHubAPIError as exc:
            results.append(RuffFileResult(item.filename, f"source_{exc.kind}", message="Source could not be retrieved for analysis."))
    findings = tuple(finding for result in results for finding in result.findings)
    statuses = {result.status for result in results}
    if statuses == {"completed"}:
        status = "completed"
    elif findings:
        status = "partial"
    else:
        status = next(iter(statuses)) if len(statuses) == 1 else "partial"
    return RuffReview(status, findings, tuple(results))
