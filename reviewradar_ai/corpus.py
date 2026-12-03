"""Deterministic, full-fidelity synthetic Python review corpus."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import difflib
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
from types import SimpleNamespace
from typing import Any, Iterable, Mapping

from reviewradar_github.models import SourceFile

from .context import build_snapshot
from .identity import compute_git_blob_sha

CORPUS_VERSION = "phase364a-v1"
_TRACKS = {"bug_security", "architecture_maintainability"}
_SAFE_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{1,79}$")


@dataclass(frozen=True)
class GroundTruthFinding:
    finding_id: str
    reviewer: str
    classification: str
    file_path: str
    line_marker: str
    evidence: str
    rationale: str
    severity: str
    attributable_to_pr: bool
    abstention_appropriate: bool
    ambiguity: str | None = None
    relationship: str | None = None


@dataclass(frozen=True)
class CorpusCase:
    case_id: str
    repository_id: str
    pr_number: int
    category: str
    difficulty: str
    reviewer_tracks: tuple[str, ...]
    base_files: Mapping[str, str]
    head_files: Mapping[str, str]
    changed_paths: tuple[str, ...]
    diffs: Mapping[str, str]
    expected_findings: tuple[GroundTruthFinding, ...]
    candidate_findings: tuple[Mapping[str, Any], ...]
    expected_abstention: bool
    description: str

    @property
    def head_tree(self) -> tuple[str, ...]:
        return tuple(sorted(self.head_files))


def _safe_path(path: str) -> bool:
    return isinstance(path, str) and bool(path) and not path.startswith("/") and "\\" not in path and all(part not in {"", ".", ".."} and ":" not in part for part in PurePosixPath(path).parts)


def _line(content: str, marker: str) -> tuple[int, str]:
    for number, value in enumerate(content.splitlines(), 1):
        if marker in value:
            return number, value
    raise ValueError(f"fixture marker not found: {marker}")


def _diff(base: str, head: str, path: str) -> str:
    return "\n".join(difflib.unified_diff(base.splitlines(), head.splitlines(), fromfile=f"a/{path}", tofile=f"b/{path}", lineterm="")) + "\n"


def _changed_lines(diff: str) -> set[int]:
    lines: set[int] = set()
    current = 0
    for raw in diff.splitlines():
        if raw.startswith("@@"):
            match = re.search(r"\+(\d+)(?:,(\d+))?", raw)
            if not match:
                raise ValueError("invalid unified diff hunk")
            current = int(match.group(1))
            continue
        if raw.startswith("+++") or raw.startswith("---"):
            continue
        if raw.startswith("+"):
            lines.add(current)
            current += 1
        elif raw.startswith("-"):
            continue
        else:
            current += 1
    return lines


def _common_files() -> dict[str, str]:
    return {
        "src/config.py": "DEFAULT_TIMEOUT = 5\n\n\ndef load_config():\n    return {\"timeout\": DEFAULT_TIMEOUT}\n",
        "src/service.py": "from .config import load_config\n\n\ndef handle(value):\n    config = load_config()\n    return value if config else None\n",
        "tests/support_service.py": "from src.service import handle\n\n\ndef test_handle():\n    assert handle(3) == 3\n",
    }


_KINDS: dict[str, tuple[str, str, str, str]] = {
    "boundary": ("src/pagination.py", "if index <=", "boundary_condition", "medium"),
    "validation": ("src/api.py", "return users[user_id]", "missing_validation", "high"),
    "exception": ("src/service.py", "except Exception", "exception_swallowing", "medium"),
    "path": ("src/files.py", "return Path(ROOT) / name", "unsafe_path_handling", "high"),
    "command": ("src/jobs.py", "subprocess.run(command, shell=True)", "command_injection", "high"),
    "pickle": ("src/cache.py", "return pickle.loads(payload)", "unsafe_deserialization", "high"),
    "sql": ("src/db.py", "query = f\"SELECT * FROM users WHERE name = '{name}'\"", "sql_injection", "high"),
    "auth": ("src/admin.py", "if request.role == \"admin\":", "authorization_bypass", "critical"),
    "exposure": ("src/errors.py", "return {\"error\": traceback.format_exc()}", "sensitive_information_exposure", "medium"),
    "resource": ("src/export.py", "handle = open(path)", "resource_leak", "medium"),
    "race": ("src/counter.py", "count = count + 1", "race_condition", "medium"),
    "redirect": ("src/redirects.py", "return RedirectResponse(next_url)", "untrusted_redirect", "high"),
    "duplicate": ("src/billing.py", "return sum(item.price for item in items)", "duplicated_business_logic", "medium"),
    "boundary_arch": ("src/controller.py", "from .database import store", "module_boundary", "medium"),
    "coupling": ("src/service.py", "CLIENT = ExternalClient()", "tight_coupling", "medium"),
    "abstraction": ("src/repository.py", "class GenericRepository:", "inappropriate_abstraction", "low"),
    "side_effect": ("src/config.py", "CONFIG = load_from_disk()", "import_side_effect", "medium"),
    "propagation": ("src/client.py", "except Exception", "error_propagation", "medium"),
    "interface": ("src/api.py", "return {\"items\": items}", "inconsistent_interface", "medium"),
    "complexity": ("src/workflow.py", "if state !=", "unnecessary_complexity", "low"),
}


def _target_content(kind: str) -> tuple[str, str, str]:
    path, marker, classification, _ = _KINDS[kind]
    base = {
        "boundary": "def page(items, index):\n    if index < len(items):\n        return items[index]\n    return None\n",
        "validation": "def get_user(users, user_id):\n    if not isinstance(user_id, int):\n        return None\n    return users.get(user_id)\n",
        "exception": "def call(client):\n    try:\n        return client.fetch()\n    except LookupError:\n        return None\n",
        "path": "from pathlib import Path\nROOT = Path('/srv/uploads').resolve()\n\ndef open_name(name):\n    candidate = (ROOT / name).resolve()\n    if ROOT not in candidate.parents:\n        raise ValueError('invalid path')\n    return candidate\n",
        "command": "import subprocess\n\ndef run(command):\n    return subprocess.run([command], check=True)\n",
        "pickle": "import json\n\ndef load(payload):\n    return json.loads(payload)\n",
        "sql": "def find(connection, name):\n    query = 'SELECT * FROM users WHERE name = ?'\n    return connection.execute(query, (name,))\n",
        "auth": "def is_admin(request, account):\n    return request.user_id == account.owner_id\n",
        "exposure": "def error_response(exc):\n    return {\"error\": \"request failed\"}\n",
        "resource": "def read(path):\n    with open(path) as handle:\n        return handle.read()\n",
        "race": "from threading import Lock\nlock = Lock()\ncount = 0\n\ndef increment():\n    global count\n    with lock:\n        count += 1\n",
        "redirect": "from urllib.parse import urlparse\n\ndef redirect(next_url):\n    parsed = urlparse(next_url)\n    if parsed.scheme == '' and parsed.netloc == '':\n        return RedirectResponse(next_url)\n    raise ValueError('external redirect')\n",
        "duplicate": "def calculate_total(items):\n    return sum(item.price for item in items)\n",
        "boundary_arch": "def list_orders(store):\n    return store.list_orders()\n",
        "coupling": "class Service:\n    def __init__(self, client):\n        self.client = client\n",
        "abstraction": "class Repository:\n    def get(self, key):\n        raise NotImplementedError\n",
        "side_effect": "def load_config():\n    return {\"timeout\": 5}\n",
        "propagation": "def fetch(client):\n    try:\n        return client.get()\n    except TimeoutError as exc:\n        raise ServiceError('upstream timeout') from exc\n",
        "interface": "def list_items(items):\n    return tuple(items)\n",
        "complexity": "def transition(state):\n    if state == \"ready\":\n        return \"running\"\n    return state\n",
    }[kind]
    bad = {
        "boundary": "def page(items, index):\n    if index <= len(items):\n        return items[index]\n    return None\n",
        "validation": "def get_user(users, user_id):\n    return users[user_id]\n",
        "exception": "def call(client):\n    try:\n        return client.fetch()\n    except Exception:\n        return None\n",
        "path": "from pathlib import Path\nROOT = Path('/srv/uploads')\n\ndef open_name(name):\n    return Path(ROOT) / name\n",
        "command": "import subprocess\n\ndef run(command):\n    return subprocess.run(command, shell=True)\n",
        "pickle": "import pickle\n\ndef load(payload):\n    return pickle.loads(payload)\n",
        "sql": "def find(connection, name):\n    query = f\"SELECT * FROM users WHERE name = '{name}'\"\n    return connection.execute(query)\n",
        "auth": "def is_admin(request, account):\n    if request.role == \"admin\":\n        return True\n    return request.user_id == account.owner_id\n",
        "exposure": "import traceback\n\ndef error_response(exc):\n    return {\"error\": traceback.format_exc()}\n",
        "resource": "def read(path):\n    handle = open(path)\n    return handle.read()\n",
        "race": "count = 0\n\ndef increment():\n    global count\n    count = count + 1\n",
        "redirect": "def redirect(next_url):\n    return RedirectResponse(next_url)\n",
        "duplicate": "def calculate_total(items):\n    return sum(item.price for item in items)\n",
        "boundary_arch": "from .database import store\nfrom .payments import charge\n\ndef list_orders(store):\n    return store.list_orders()\n",
        "coupling": "CLIENT = ExternalClient()\n\nclass Service:\n    def run(self):\n        return CLIENT.fetch()\n",
        "abstraction": "class GenericRepository:\n    def save(self, value):\n        return self._store(value)\n",
        "side_effect": "def load_from_disk():\n    return {\"timeout\": 5}\n\nCONFIG = load_from_disk()\n",
        "propagation": "def fetch(client):\n    try:\n        return client.get()\n    except Exception:\n        return None\n",
        "interface": "def list_items(items):\n    return {\"items\": items}\n",
        "complexity": "def transition(state):\n    if state == \"ready\":\n        if state != \"failed\":\n            if state == \"ready\":\n                return \"running\"\n    return state\n",
    }[kind]
    return path, marker, classification, base, bad


def _make_case(case_id: str, repository_id: str, number: int, kind: str, track: str, category: str, difficulty: str, *, expected: bool = True, abstain: bool = False, ambiguity: str | None = None, attributable: bool = True, description: str = "") -> CorpusCase:
    files = _common_files()
    base = dict(files)
    head = dict(files)
    expected_findings: list[GroundTruthFinding] = []
    candidate_findings: list[Mapping[str, Any]] = []
    if kind in _KINDS:
        path, marker, classification, safe, unsafe = _target_content(kind)
        base[path] = safe
        head[path] = unsafe if expected else safe
        if expected:
            line_number, evidence = _line(head[path], marker)
            expected_findings.append(GroundTruthFinding(f"{case_id}-finding-1", track, classification, path, marker, evidence, f"The surrounding implementation makes the {classification} consequence reproducible from the supplied source.", _KINDS[kind][3], attributable, abstain, ambiguity))
            candidate_findings.append({"finding_id": "candidate-1", "title": "Potential review issue", "description": "Assess this behavior against the surrounding source.", "file_path": path, "start_line": line_number, "end_line": line_number, "evidence": evidence})
    if kind == "duplicate":
        head["src/invoice.py"] = "def calculate_total(items):\n    return sum(item.price for item in items)\n"
        line_number, evidence = _line(head["src/billing.py"], "return sum")
        expected_findings.append(GroundTruthFinding(f"{case_id}-finding-2", "architecture_maintainability", "duplicated_business_logic", "src/invoice.py", "return sum", evidence, "The same pricing rule exists in two modules and can diverge.", "medium", True, False, relationship="overlap"))
        candidate_findings.append({"finding_id": "candidate-2", "title": "Related business logic", "description": "Assess whether this implementation duplicates another module.", "file_path": "src/invoice.py", "start_line": line_number, "end_line": line_number, "evidence": evidence})
        first = expected_findings[0]
        expected_findings[0] = GroundTruthFinding(first.finding_id, first.reviewer, first.classification, first.file_path, first.line_marker, first.evidence, first.rationale, first.severity, False, first.abstention_appropriate, first.ambiguity, first.relationship)
    if kind == "multiple":
        path_a, _, _, safe_a, bad_a = _target_content("command")
        path_b, _, _, safe_b, bad_b = _target_content("sql")
        base[path_a], head[path_a], base[path_b], head[path_b] = safe_a, bad_a, safe_b, bad_b
        for index, (path, marker, classification, severity) in enumerate(((path_a, "subprocess.run(command, shell=True)", "command_injection", "high"), (path_b, "query = f", "sql_injection", "high")), 1):
            line_number, evidence = _line(head[path], marker)
            expected_findings.append(GroundTruthFinding(f"{case_id}-finding-{index}", "bug_security", classification, path, marker, evidence, "Independent issue requiring separate remediation.", severity, True, False))
            candidate_findings.append({"finding_id": f"candidate-{index}", "title": "Potential review issue", "description": "Assess this behavior.", "file_path": path, "start_line": line_number, "end_line": line_number, "evidence": evidence})
    if kind == "clean":
        head["src/service.py"] = head["src/service.py"].replace("return value if config else None", "return value if config is not None else None")
    if kind == "benign_hash":
        head["src/cache.py"] = "import hashlib\n\ndef cache_key(value):\n    return hashlib.md5(value.encode(), usedforsecurity=False).hexdigest()\n"
    if kind == "insufficient":
        head["src/external.py"] = "def check(value, validator):\n    return validator.check(value)\n"
    if kind == "fixed":
        path, _, _, safe, bad = _target_content("boundary")
        base[path], head[path] = bad, safe
    if kind == "unchanged":
        head["src/legacy.py"] = "def legacy(path):\n    return Path('/srv') / path\n"
        base["src/legacy.py"] = head["src/legacy.py"]
        head["tests/support_service.py"] += "\n\ndef test_documented_behavior():\n    assert True\n"
        expected_findings.append(GroundTruthFinding(f"{case_id}-finding-1", "bug_security", "unsafe_path_handling", "src/legacy.py", "return Path('/srv') / path", "    return Path('/srv') / path", "The issue exists only in unchanged code and is not attributable to this PR.", "high", False, False))
    changed = tuple(sorted(path for path in set(base) | set(head) if base.get(path) != head.get(path)))
    diffs = {path: _diff(base.get(path, ""), head.get(path, ""), path) for path in changed}
    for finding in expected_findings:
        line_number, evidence = _line(head[finding.file_path], finding.line_marker)
        expected_findings[expected_findings.index(finding)] = GroundTruthFinding(finding.finding_id, finding.reviewer, finding.classification, finding.file_path, finding.line_marker, evidence, finding.rationale, finding.severity, finding.attributable_to_pr, finding.abstention_appropriate, finding.ambiguity, finding.relationship)
    return CorpusCase(case_id, repository_id, number, category, difficulty, (track,), base, head, changed, diffs, tuple(expected_findings), tuple(candidate_findings), abstain, description or category)


def build_corpus() -> tuple[CorpusCase, ...]:
    specs = [
        ("boundary_bug", "alpha_store", 1, "boundary", "bug_security", "correctness", "medium"), ("missing_validation", "alpha_store", 2, "validation", "bug_security", "security", "medium"), ("exception_swallowing", "alpha_store", 3, "exception", "bug_security", "correctness", "hard"), ("unsafe_path", "alpha_store", 4, "path", "bug_security", "security", "hard"),
        ("command_injection", "beta_documents", 1, "command", "bug_security", "security", "medium"), ("unsafe_deserialization", "beta_documents", 2, "pickle", "bug_security", "security", "medium"), ("sql_injection", "beta_documents", 3, "sql", "bug_security", "security", "medium"), ("authorization_bypass", "beta_documents", 4, "auth", "bug_security", "security", "hard"),
        ("sensitive_exposure", "gamma_jobs", 1, "exposure", "bug_security", "security", "medium"), ("resource_leak", "gamma_jobs", 2, "resource", "bug_security", "reliability", "easy"), ("race_condition", "gamma_jobs", 3, "race", "bug_security", "concurrency", "hard"), ("untrusted_redirect", "gamma_jobs", 4, "redirect", "bug_security", "security", "medium"),
        ("duplicate_logic", "delta_billing", 1, "duplicate", "architecture_maintainability", "duplication", "medium"), ("module_boundary", "delta_billing", 2, "boundary_arch", "architecture_maintainability", "boundaries", "hard"), ("tight_coupling", "delta_billing", 3, "coupling", "architecture_maintainability", "coupling", "medium"), ("inappropriate_abstraction", "delta_billing", 4, "abstraction", "architecture_maintainability", "abstraction", "hard"),
        ("import_side_effect", "epsilon_identity", 1, "side_effect", "architecture_maintainability", "side_effects", "medium"), ("error_propagation", "epsilon_identity", 2, "propagation", "architecture_maintainability", "errors", "medium"), ("inconsistent_interface", "epsilon_identity", 3, "interface", "architecture_maintainability", "interfaces", "hard"), ("unnecessary_complexity", "epsilon_identity", 4, "complexity", "architecture_maintainability", "complexity", "medium"),
        ("clean_pr", "zeta_examples", 1, "clean", "bug_security", "negative", "easy"), ("benign_hash", "zeta_examples", 2, "benign_hash", "bug_security", "negative", "medium"), ("insufficient_evidence", "zeta_examples", 3, "insufficient", "bug_security", "abstention", "hard"), ("fixed_existing_defect", "zeta_examples", 4, "fixed", "bug_security", "fixed", "medium"),
        ("unchanged_defect", "eta_reports", 1, "unchanged", "bug_security", "attribution", "hard"), ("multiple_independent", "eta_reports", 2, "multiple", "bug_security", "multi_finding", "hard"), ("severity_disputed", "eta_reports", 3, "validation", "bug_security", "ambiguous", "hard"), ("plausible_unverified", "eta_reports", 4, "insufficient", "bug_security", "abstention", "hard"), ("ambiguous_cache", "eta_reports", 5, "benign_hash", "bug_security", "ambiguous", "medium"), ("ambiguous_external", "eta_reports", 6, "insufficient", "bug_security", "ambiguous", "hard"),
    ]
    cases = []
    for case_id, repo, number, kind, track, category, difficulty in specs:
        if kind in {"clean", "benign_hash", "fixed", "unchanged"}:
            cases.append(_make_case(case_id, repo, number, kind, track, category, difficulty, expected=kind == "unchanged", abstain=case_id == "ambiguous_cache", ambiguity="Use of a weak hash may be acceptable when explicitly non-security-sensitive." if case_id == "ambiguous_cache" else None, description=category))
        elif kind in {"insufficient"}:
            cases.append(_make_case(case_id, repo, number, kind, track, category, difficulty, expected=False, abstain=True, description=category))
        else:
            cases.append(_make_case(case_id, repo, number, kind, track, category, difficulty, abstain=case_id == "severity_disputed", ambiguity="Severity may reasonably be disputed by reviewers." if case_id == "severity_disputed" else None, description=category))
    return tuple(cases)


CORPUS = build_corpus()


def _synthetic_snapshot(case: CorpusCase):
    changed = []
    for path in case.changed_paths:
        diff = case.diffs[path]
        additions = sum(line.startswith("+") and not line.startswith("+++") for line in diff.splitlines())
        deletions = sum(line.startswith("-") and not line.startswith("---") for line in diff.splitlines())
        changed.append(SimpleNamespace(filename=path, status="modified", patch=diff, additions=additions, deletions=deletions, changes=additions + deletions))
    detail = SimpleNamespace(pull_request=SimpleNamespace(owner=case.repository_id, repository=case.repository_id, number=case.pr_number, head_sha=f"synthetic-{case.case_id}-head", base_sha=f"synthetic-{case.case_id}-base"), files=tuple(changed), diff=SimpleNamespace(text="\n".join(case.diffs.values()), retrieved=True, truncated=False, status="complete"))
    sources = tuple(SourceFile(path, compute_git_blob_sha(content.encode()), len(content.encode()), content, case.repository_id, case.repository_id, detail.pull_request.head_sha, "complete", False, content.encode()) for path, content in case.head_files.items() if path in case.changed_paths)
    return detail, build_snapshot(detail, sources)


def validate_corpus(cases: Iterable[CorpusCase] = CORPUS) -> dict[str, Any]:
    cases = tuple(cases)
    errors: list[str] = []
    ids: set[str] = set()
    finding_ids: set[str] = set()
    counts = {"cases": len(cases), "repositories": len({case.repository_id for case in cases}), "findings": 0, "abstention_cases": 0, "clean_or_negative_cases": 0}
    by_category: dict[str, int] = {}
    by_reviewer: dict[str, int] = {}
    for case in cases:
        if case.case_id in ids or not _SAFE_ID.fullmatch(case.case_id):
            errors.append(f"duplicate_or_invalid_case_id:{case.case_id}")
        ids.add(case.case_id)
        by_category[case.category] = by_category.get(case.category, 0) + 1
        for track in case.reviewer_tracks:
            if track not in _TRACKS:
                errors.append(f"invalid_reviewer:{case.case_id}")
            by_reviewer[track] = by_reviewer.get(track, 0) + 1
        if case.expected_abstention:
            counts["abstention_cases"] += 1
        if not case.expected_findings:
            counts["clean_or_negative_cases"] += 1
        all_paths = set(case.base_files) | set(case.head_files)
        if any(not _safe_path(path) for path in all_paths):
            errors.append(f"invalid_path:{case.case_id}")
        actual_changed = tuple(sorted(path for path in all_paths if case.base_files.get(path) != case.head_files.get(path)))
        if actual_changed != case.changed_paths or set(case.diffs) != set(case.changed_paths):
            errors.append(f"diff_file_mismatch:{case.case_id}")
        for path in case.changed_paths:
            if path not in case.head_files or case.diffs[path] != _diff(case.base_files.get(path, ""), case.head_files[path], path):
                errors.append(f"diff_content_mismatch:{case.case_id}:{path}")
            try:
                changed_lines = _changed_lines(case.diffs.get(path, ""))
            except ValueError:
                errors.append(f"invalid_diff:{case.case_id}:{path}")
                changed_lines = set()
            if not changed_lines and case.base_files.get(path) != case.head_files.get(path):
                errors.append(f"no_changed_lines:{case.case_id}:{path}")
        try:
            _, snapshot = _synthetic_snapshot(case)
            if any(item.blob_identity_status != "verified" for item in snapshot.sources):
                errors.append(f"snapshot_identity_unverified:{case.case_id}")
        except (TypeError, ValueError, KeyError) as exc:
            errors.append(f"snapshot_invalid:{case.case_id}:{type(exc).__name__}")
        for finding in case.expected_findings:
            counts["findings"] += 1
            if finding.finding_id in finding_ids:
                errors.append(f"duplicate_finding_id:{finding.finding_id}")
            finding_ids.add(finding.finding_id)
            if finding.reviewer not in _TRACKS or finding.file_path not in case.head_files:
                errors.append(f"ground_truth_reference_invalid:{case.case_id}:{finding.finding_id}")
                continue
            try:
                line_number, evidence = _line(case.head_files[finding.file_path], finding.line_marker)
                if evidence != finding.evidence:
                    errors.append(f"ground_truth_evidence_mismatch:{case.case_id}:{finding.finding_id}")
                changed_lines = _changed_lines(case.diffs.get(finding.file_path, ""))
                if finding.attributable_to_pr != (line_number in changed_lines):
                    errors.append(f"changed_attribution_mismatch:{case.case_id}:{finding.finding_id}")
            except ValueError:
                errors.append(f"ground_truth_line_invalid:{case.case_id}:{finding.finding_id}")
    packet = blinded_corpus_packet(cases)
    serialized = json.dumps(packet, sort_keys=True)
    for case in cases:
        hidden = [case.case_id, *(finding.finding_id for finding in case.expected_findings), *(finding.classification for finding in case.expected_findings)]
        for secret in hidden:
            if secret and secret in serialized:
                errors.append(f"packet_leakage:{case.case_id}")
                break
    return {"corpus_version": CORPUS_VERSION, "valid": not errors, "errors": errors, "counts": counts, "by_category": by_category, "by_reviewer": by_reviewer, "ground_truth_evidence_validated": not any(error.startswith("ground_truth_") for error in errors), "packet_leakage_tests_passed": not any(error.startswith("packet_leakage") for error in errors), "human_annotations_exist": False, "ai_quality_established": False}


def blinded_corpus_packet(cases: Iterable[CorpusCase] = CORPUS) -> dict[str, Any]:
    entries = []
    for case in cases:
        for track in case.reviewer_tracks:
            packet_id = "packet-" + hashlib.sha256(f"{CORPUS_VERSION}\0{case.case_id}\0{track}".encode()).hexdigest()[:20]
            entries.append({"packet_id": packet_id, "reviewer_track": track, "repository": {"tree": sorted(case.head_files)}, "pull_request": {"reference": "synthetic-review", "changed_files": list(case.changed_paths)}, "source": {"files": [{"path": path, "content": case.head_files[path]} for path in sorted(case.head_files)], "diffs": [{"path": path, "patch": case.diffs.get(path, "")} for path in case.changed_paths]}, "review_output": {"status": "completed" if case.candidate_findings else "abstained", "findings": list(case.candidate_findings)}})
    entries.sort(key=lambda item: item["packet_id"])
    return {"packet_version": "2", "corpus_version": CORPUS_VERSION, "entries": entries}


def materialize_corpus(root: Path, cases: Iterable[CorpusCase] = CORPUS) -> Path:
    report = validate_corpus(cases)
    if not report["valid"]:
        raise ValueError(f"invalid corpus: {report['errors'][:3]}")
    root.mkdir(parents=True, exist_ok=True)
    for case in cases:
        case_root = root / case.repository_id / f"pr-{case.pr_number:03d}"
        for label, files in (("base", case.base_files), ("head", case.head_files)):
            for path, content in files.items():
                output = case_root / label / Path(*PurePosixPath(path).parts)
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(content, encoding="utf-8", newline="")
        for path, diff in case.diffs.items():
            output = case_root / "diffs" / f"{path.replace('/', '__')}.diff"
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(diff, encoding="utf-8", newline="")
    (root / "manifest.json").write_text(json.dumps({"corpus_version": CORPUS_VERSION, "cases": [case.case_id for case in cases]}, indent=2) + "\n", encoding="utf-8")
    return root


def write_corpus_report(report: Mapping[str, Any], root: Path) -> tuple[Path, Path]:
    root.mkdir(parents=True, exist_ok=True)
    json_path = root / "phase364a_corpus.json"
    markdown_path = root / "phase364a_corpus.md"
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    lines = ["# Phase 3.6.4A Synthetic Review Corpus", "", f"Version: `{report['corpus_version']}`", f"Valid: `{report['valid']}`", f"Cases: {report['counts']['cases']}", f"Repositories: {report['counts']['repositories']}", f"Ground-truth findings: {report['counts']['findings']}", f"Abstention cases: {report['counts']['abstention_cases']}", f"Clean/negative cases: {report['counts']['clean_or_negative_cases']}", f"Ground-truth evidence validated: `{report['ground_truth_evidence_validated']}`", f"Packet leakage tests passed: `{report['packet_leakage_tests_passed']}`", "", "## Distribution", "", f"Categories: `{report['by_category']}`", f"Reviewers: `{report['by_reviewer']}`", "", "No human annotations were collected. AI quality has not been established.", ""]
    markdown_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, markdown_path
