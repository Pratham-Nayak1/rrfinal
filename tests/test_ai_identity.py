from types import SimpleNamespace

import pytest

from reviewradar_ai.context import build_snapshot
from reviewradar_ai.context import build_context
from reviewradar_ai.identity import (
    BlobIdentityStatus,
    compute_git_blob_sha,
    verify_blob_identity,
)
from reviewradar_ai.provider import FakeProvider
from reviewradar_ai.reviewers import BugSecurityReviewer
from reviewradar_github.models import ChangedFile, DiffResult, SourceFile


def _detail():
    pr = SimpleNamespace(owner="org", repository="repo", number=7, head_sha="head", base_sha="base")
    changed = ChangedFile("src/app.py", None, "modified", 1, 0, 1, None, None, None)
    return SimpleNamespace(pull_request=pr, files=(changed,), diff=DiffResult("", False, False))


def _source(content: bytes, sha: str | None = None, text: str | None = None):
    decoded = content.decode("utf-8") if text is None else text
    return SourceFile("src/app.py", sha or compute_git_blob_sha(content), len(content), decoded, "org", "repo", "head", "complete", False, content)


def test_git_blob_sha_matches_known_vector():
    raw = b"hello\n"
    assert compute_git_blob_sha(raw) == "ce013625030ba8dba906f756967f9e9ca394464a"
    result = verify_blob_identity(raw, compute_git_blob_sha(raw))
    assert result.status is BlobIdentityStatus.VERIFIED


@pytest.mark.parametrize(
    ("raw", "retrieval_sha", "expected"),
    [
        (b"changed\n", compute_git_blob_sha(b"original\n"), BlobIdentityStatus.MISMATCH),
        (b"value\n", "not-a-sha", BlobIdentityStatus.MALFORMED),
        (b"value\n", "a" * 64, BlobIdentityStatus.UNSUPPORTED),
    ],
)
def test_blob_identity_rejects_mismatch_and_malformed_sha(raw, retrieval_sha, expected):
    assert verify_blob_identity(raw, retrieval_sha).status is expected


def test_blob_identity_handles_empty_unicode_and_newline_sensitive_content():
    empty = b""
    assert verify_blob_identity(empty, compute_git_blob_sha(empty)).status is BlobIdentityStatus.VERIFIED
    unicode_raw = "café\n".encode("utf-8")
    assert verify_blob_identity(unicode_raw, compute_git_blob_sha(unicode_raw)).status is BlobIdentityStatus.VERIFIED
    assert verify_blob_identity(b"line\r\n", compute_git_blob_sha(b"line\n")).status is BlobIdentityStatus.MISMATCH


def test_blob_identity_supports_binary_bytes_without_text_reencoding():
    raw = bytes(range(256))
    result = verify_blob_identity(raw, compute_git_blob_sha(raw))
    assert result.status is BlobIdentityStatus.VERIFIED
    assert result.byte_length == 256


def test_missing_raw_bytes_or_sha_remains_unavailable_but_keeps_local_hash():
    raw = b"value = 1\n"
    result = verify_blob_identity(raw, None)
    assert result.status is BlobIdentityStatus.UNAVAILABLE
    assert result.local_sha256


def test_snapshot_rejects_raw_bytes_that_do_not_match_text_or_utf8():
    with pytest.raises(ValueError, match="raw bytes"):
        build_snapshot(_detail(), (_source(b"other\n", text="value\n"),))
    with pytest.raises(ValueError, match="UTF-8"):
        build_snapshot(_detail(), (_source(b"\xff", text="value\n"),))


def test_snapshot_marks_blob_mismatch_incomplete():
    raw = b"value = 1\n"
    source = _source(raw, sha=compute_git_blob_sha(b"different\n"))
    snapshot = build_snapshot(_detail(), (source,))
    assert snapshot.sources[0].blob_identity_status == "mismatch"
    assert snapshot.incomplete_paths == ("src/app.py",)


def test_blob_mismatch_blocks_provider_review():
    raw = b"value = 1\n"
    source = _source(raw, sha=compute_git_blob_sha(b"different\n"))
    snapshot = build_snapshot(_detail(), (source,))
    provider = FakeProvider({})
    result = BugSecurityReviewer(provider).review(snapshot, build_context(snapshot, _detail()))
    assert result.status == "incomplete_context"
    assert provider.calls == []
