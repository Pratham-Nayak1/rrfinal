from types import SimpleNamespace

import pytest

from reviewradar_ai.context import ContextLimits, build_context, build_snapshot
from reviewradar_github.models import ChangedFile, DiffResult, SourceFile


def _detail(path="src/app.py", head="head"):
    pr = SimpleNamespace(owner="org", repository="repo", number=7, head_sha=head, base_sha="base")
    changed = ChangedFile(path, None, "modified", 1, 0, 1, "@@ -1 +1 @@\n-old\n+new", None, None)
    return SimpleNamespace(pull_request=pr, files=(changed,), diff=DiffResult("", False, False))


def _source(path="src/app.py", content="value = 1\n", ref="head"):
    return SourceFile(path, "blob", len(content.encode()), content, "org", "repo", ref, "complete", True)


def test_snapshot_binds_repository_pr_head_path_blob_and_content():
    snapshot = build_snapshot(_detail(), (_source(),), 11)
    assert snapshot.identity.repository_id == 11
    assert snapshot.identity.requested_head_sha == "head"
    assert snapshot.sources[0].content_sha256
    assert snapshot.identity.snapshot_id
    assert snapshot.identity.snapshot_id != build_snapshot(_detail(), (_source(content="value = 2\n"),), 11).identity.snapshot_id


@pytest.mark.parametrize("path", ["../secret.py", "/absolute.py", "src\\secret.py", "src/./secret.py"])
def test_snapshot_rejects_unsafe_paths(path):
    with pytest.raises(ValueError):
        build_snapshot(_detail(path), (_source(path),))


def test_snapshot_rejects_stale_or_duplicate_sources():
    with pytest.raises(ValueError):
        build_snapshot(_detail(), (_source(ref="old"),))
    with pytest.raises(ValueError):
        build_snapshot(_detail(), (_source(), _source()))
    with pytest.raises(ValueError):
        detail = _detail("src/App.py")
        detail.files = (detail.files[0], ChangedFile("src/app.py", None, "modified", 0, 0, 0, None, None, None))
        build_snapshot(detail, (_source("src/App.py"), _source("src/app.py")))


def test_missing_changed_source_is_recorded_as_incomplete():
    detail = _detail()
    snapshot = build_snapshot(detail, ())
    assert snapshot.incomplete_paths == ("src/app.py",)


def test_context_is_bounded_and_snapshot_bound():
    detail = _detail()
    snapshot = build_snapshot(detail, (_source(content="x" * 100),))
    context = build_context(snapshot, detail, limits=ContextLimits(max_source_chars_per_file=10, max_total_chars=10, max_patch_chars=5))
    assert context.snapshot_id == snapshot.identity.snapshot_id
    assert len(context.items[0].content) == 10
    assert sum(len(item.content) for item in context.items) <= 10
    assert context.truncated
