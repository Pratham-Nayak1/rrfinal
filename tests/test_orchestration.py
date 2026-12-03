from reviewradar_ai import FakeProvider, ReviewOrchestrator, compute_git_blob_sha
from reviewradar_analysis.ruff import RuffFileResult
from reviewradar_github.models import ChangedFile, DiffResult, GitHubPullRequest, PullRequestDetail, SourceFile


def _detail():
    pr = GitHubPullRequest("org", "repo", 7, "Fix", "", "author", "open", False, "feature", "main", "base", "head", None, None, 1, 1, 0, "")
    changed = ChangedFile("src/app.py", None, "modified", 1, 0, 1, "@@ -1 +1 @@\n+value = 1\n", None, None)
    return PullRequestDetail(pr, (changed,), DiffResult("diff", True, False, "completed"))


class Service:
    def __init__(self, source=True):
        self.detail = _detail()
        self.source = source

    def get_pull_request_detail(self, *_args, **_kwargs):
        return self.detail

    def get_pull_request_file_content(self, *_args, **_kwargs):
        if not self.source:
            from reviewradar_github.errors import GitHubAPIError
            raise GitHubAPIError("not_found", "missing")
        raw = b"value = 1\n"
        return SourceFile("src/app.py", compute_git_blob_sha(raw), len(raw), raw.decode(), "org", "repo", "head", "complete", True, raw)


class CleanRuff:
    def analyze(self, path, source, patch=None):
        return RuffFileResult(path, "completed")


class CleanBandit:
    def analyze(self, path, source, patch=None):
        return type("Result", (), {"status": "completed", "findings": ()})()


def _provider_response(request):
    return {"schema_version": "1", "reviewer": request.reviewer.value, "status": "completed", "findings": []}


def test_mocked_end_to_end_review_completes_without_external_requests():
    result = ReviewOrchestrator(Service(), FakeProvider(_provider_response), ruff=CleanRuff(), bandit=CleanBandit()).run("org", "repo", 7)
    assert result.status == "completed"
    assert result.snapshot is not None and not result.snapshot.incomplete_paths
    assert result.ai_review is not None
    assert result.ai_review.status == "completed"
    assert {stage.name for stage in result.stages} >= {"snapshot", "ruff", "bandit", "ai_review"}


def test_incomplete_source_never_reports_clean_or_calls_ai():
    provider = FakeProvider(_provider_response)
    result = ReviewOrchestrator(Service(False), provider, ruff=CleanRuff(), bandit=CleanBandit()).run("org", "repo", 7)
    assert result.status == "partial"
    assert result.snapshot is not None and result.snapshot.incomplete_paths
    assert provider.calls == []


def test_provider_failure_preserves_static_stage_result():
    result = ReviewOrchestrator(Service(), FakeProvider(RuntimeError("offline")), ruff=CleanRuff(), bandit=CleanBandit()).run("org", "repo", 7)
    assert result.status == "partial"
    assert result.static_review is not None
    assert result.ai_review is not None
    assert result.ai_review.reviewer_statuses["bug_security"] == "provider_failed"
