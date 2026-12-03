"""Snapshot-bound, bounded context construction."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import PurePosixPath
from typing import Any

from reviewradar_github.models import ChangedFile, PullRequestDetail, SourceFile

from .contracts import ContextItem, ReviewContext, ReviewSnapshot, SnapshotIdentity, SourceSnapshot
from .identity import BlobIdentityStatus, verify_blob_identity


@dataclass(frozen=True)
class ContextLimits:
    max_files: int = 20
    max_source_chars_per_file: int = 30_000
    max_patch_chars: int = 20_000
    max_total_chars: int = 120_000
    max_static_items: int = 40


def _safe_path(path: str) -> str:
    if not isinstance(path, str) or not path or "\\" in path or path.startswith("/") or any(part in {"", ".", ".."} for part in path.split("/")):
        raise ValueError("invalid source path")
    parts = PurePosixPath(path).parts
    if not parts or any(part in {"", ".", ".."} for part in parts) or any(":" in part for part in parts):
        raise ValueError("invalid source path")
    return path


def build_snapshot(detail: PullRequestDetail, sources: tuple[SourceFile, ...], repository_id: int | None = None) -> ReviewSnapshot:
    pr = detail.pull_request
    identity = SnapshotIdentity.create(pr.owner, pr.repository, pr.number, pr.head_sha, pr.base_sha, repository_id)
    changed_paths = tuple(_safe_path(item.filename) for item in detail.files)
    if len({path.casefold() for path in changed_paths}) != len(changed_paths):
        raise ValueError("duplicate changed file path")
    seen: set[str] = set()
    normalized: list[SourceSnapshot] = []
    for source in sources:
        path = _safe_path(source.path)
        if path.casefold() in seen:
            raise ValueError("duplicate source file path")
        seen.add(path.casefold())
        if path not in changed_paths or source.status != "complete" or source.requested_ref != pr.head_sha:
            raise ValueError("source does not belong to the requested complete snapshot")
        if source.repository_owner and source.repository_owner != pr.owner:
            raise ValueError("source repository owner mismatch")
        if source.repository_name and source.repository_name != pr.repository:
            raise ValueError("source repository name mismatch")
        if not isinstance(source.content, str):
            raise ValueError("source content size mismatch")
        raw_bytes = source.raw_bytes
        if raw_bytes is not None:
            try:
                decoded_raw = raw_bytes.decode("utf-8") if isinstance(raw_bytes, bytes) else None
            except UnicodeDecodeError as exc:
                raise ValueError("source raw bytes are not valid UTF-8") from exc
            if not isinstance(raw_bytes, bytes) or len(raw_bytes) != source.size or decoded_raw != source.content:
                raise ValueError("source raw bytes do not match decoded content")
        else:
            raw_bytes = source.content.encode("utf-8")
            if len(raw_bytes) != source.size:
                raise ValueError("source content size mismatch")
        identity_result = verify_blob_identity(raw_bytes, source.sha or None) if source.raw_bytes is not None else None
        content_hash = hashlib.sha256(raw_bytes).hexdigest()
        normalized.append(SourceSnapshot(path, source.content, content_hash, source.sha or None, source.requested_ref, source.status, source.verified_commit_provenance, identity_result.status.value if identity_result else BlobIdentityStatus.UNAVAILABLE.value, identity_result.computed_sha if identity_result else None, content_hash))
    manifest = [{"path": item.path, "blob_sha": item.blob_sha, "computed_blob_sha": item.computed_blob_sha, "blob_identity_status": item.blob_identity_status, "content_sha256": item.content_sha256} for item in normalized]
    identity_failures = tuple(item.path for item in normalized if item.blob_identity_status in {BlobIdentityStatus.MISMATCH.value, BlobIdentityStatus.MALFORMED.value, BlobIdentityStatus.UNSUPPORTED.value})
    missing_paths = tuple(item.filename for item in detail.files if getattr(item, "status", "modified") != "removed" and item.filename.casefold() not in seen) + identity_failures
    return ReviewSnapshot(identity.bind_sources(manifest), tuple(normalized), changed_paths, detail.diff.status, missing_paths)


def build_context(snapshot: ReviewSnapshot, detail: PullRequestDetail, static_evidence: tuple[dict[str, Any], ...] = (), metadata: dict[str, str] | None = None, limits: ContextLimits | None = None) -> ReviewContext:
    limits = limits or ContextLimits()
    if len(snapshot.sources) > limits.max_files:
        raise ValueError("snapshot exceeds the context file limit")
    items: list[ContextItem] = []
    total = 0
    truncated = False
    changed = {item.filename: item for item in detail.files}
    for source in snapshot.sources:
        content = source.content[: limits.max_source_chars_per_file]
        source_truncated = len(content) < len(source.content)
        if total + len(content) > limits.max_total_chars:
            truncated = True
            break
        items.append(ContextItem("changed_source", source.path, content, 1, len(source.content.splitlines()) or 1, source_truncated))
        truncated = truncated or source_truncated
        total += len(content)
        changed_file: ChangedFile | None = changed.get(source.path)
        if changed_file and changed_file.patch:
            patch = changed_file.patch[: limits.max_patch_chars]
            if total + len(patch) <= limits.max_total_chars:
                items.append(ContextItem("patch", source.path, patch))
                total += len(patch)
            else:
                truncated = True
    if len(static_evidence) > limits.max_static_items:
        raise ValueError("too many static evidence items")
    snapshot_id = snapshot.identity.snapshot_id
    return ReviewContext(snapshot_id, tuple(items), tuple(static_evidence), dict(metadata or {}), truncated)
