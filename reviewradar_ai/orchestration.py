"""Synchronous, read-only end-to-end pull-request review orchestration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from reviewradar_analysis.bandit import BanditAnalyzer, BanditReview, analyze_pull_request_bandit
from reviewradar_analysis.evidence import UnifiedReview, build_unified_review
from reviewradar_analysis.ruff import RuffAnalyzer, RuffReview, analyze_pull_request
from reviewradar_github.errors import GitHubAPIError
from reviewradar_github.models import PullRequestDetail, SourceFile

from .aggregation import aggregate_reviews
from .context import build_context, build_snapshot
from .contracts import AggregatedReview, ReviewSnapshot, ReviewerIdentity
from .provider import ReviewProvider
from .reviewers import ArchitectureReviewer, BugSecurityReviewer, ReviewerRun
from .verification import verify_response


@dataclass(frozen=True)
class StageResult:
    name: str
    status: str
    message: str | None = None


@dataclass(frozen=True)
class ReviewResult:
    status: str
    detail: PullRequestDetail | None
    snapshot: ReviewSnapshot | None
    static_review: UnifiedReview | None
    ai_review: AggregatedReview | None
    stages: tuple[StageResult, ...]
    reviewer_runs: dict[str, ReviewerRun]


class _SnapshotService:
    def __init__(self, sources: tuple[SourceFile, ...]):
        self.sources = {source.path: source for source in sources}

    def get_pull_request_file_content(self, _owner: str, _repo: str, _number: int, path: str, _ref: str, **_kwargs: Any) -> SourceFile:
        source = self.sources.get(path)
        if source is None:
            raise GitHubAPIError("not_found", "Source file was not retrieved")
        return source


class ReviewOrchestrator:
    def __init__(self, github: Any, provider: ReviewProvider | None = None, *, ruff: RuffAnalyzer | None = None, bandit: BanditAnalyzer | None = None):
        self.github = github
        self.provider = provider
        self.ruff = ruff
        self.bandit = bandit

    def run(self, owner: str, repo: str, number: int, repository_id: int | None = None) -> ReviewResult:
        stages: list[StageResult] = []
        try:
            detail = self.github.get_pull_request_detail(owner, repo, number, repository_id=repository_id)
        except Exception as exc:
            return ReviewResult("failed", None, None, None, None, (StageResult("pull_request", "failed", _safe_error(exc)),), {})
        stages.append(StageResult("pull_request", "completed"))

        sources: list[SourceFile] = []
        source_errors: list[str] = []
        for changed in detail.files:
            if changed.status == "removed":
                continue
            try:
                source = self.github.get_pull_request_file_content(owner, repo, number, changed.filename, detail.pull_request.head_sha, repository_id=repository_id)
                if source.path != changed.filename or source.requested_ref != detail.pull_request.head_sha or source.status != "complete":
                    raise ValueError(f"incomplete source: {changed.filename}")
                sources.append(source)
            except Exception:
                source_errors.append(changed.filename)
        try:
            snapshot = build_snapshot(detail, tuple(sources), repository_id)
        except (TypeError, ValueError) as exc:
            return ReviewResult("failed", detail, None, None, None, tuple(stages + [StageResult("snapshot", "failed", str(exc))]), {})
        if snapshot.incomplete_paths or source_errors:
            stages.append(StageResult("snapshot", "partial", "Source retrieval was incomplete."))
        else:
            stages.append(StageResult("snapshot", "completed"))
        if not detail.diff.retrieved:
            stages.append(StageResult("diff", "failed", "Pull-request diff was unavailable."))
        elif detail.diff.truncated:
            stages.append(StageResult("diff", "partial", "Pull-request diff was truncated."))
        else:
            stages.append(StageResult("diff", "completed"))

        local_service = _SnapshotService(tuple(sources))
        ruff_review = self._run_ruff(local_service, detail, stages)
        bandit_review = self._run_bandit(local_service, detail, stages)
        try:
            static_review = build_unified_review(detail, ruff_review, bandit_review)
        except (TypeError, ValueError) as exc:
            static_review = None
            stages.append(StageResult("evidence", "failed", str(exc)))
        else:
            stages.append(StageResult("evidence", "completed"))

        reviewer_runs: dict[str, ReviewerRun] = {}
        if self.provider is None:
            stages.append(StageResult("ai_review", "unavailable", "No AI provider is configured."))
        elif snapshot.incomplete_paths or not detail.diff.retrieved or static_review is None:
            stages.append(StageResult("ai_review", "skipped", "Trusted snapshot or diff is incomplete."))
        else:
            try:
                context = build_context(snapshot, detail, tuple(_static_context(static_review)))
                for reviewer in (BugSecurityReviewer(self.provider), ArchitectureReviewer(self.provider)):
                    reviewer_runs[reviewer.identity.value] = reviewer.review(snapshot, context)
                statuses = [run.status for run in reviewer_runs.values()]
                stages.append(StageResult("ai_review", "completed" if all(status in {"completed", "abstained"} for status in statuses) else "partial"))
            except Exception as exc:
                stages.append(StageResult("ai_review", "failed", _safe_error(exc)))
        ai_review = None
        if snapshot is not None:
            runs = {}
            for identity in (ReviewerIdentity.BUG_SECURITY.value, ReviewerIdentity.ARCHITECTURE_MAINTAINABILITY.value):
                run = reviewer_runs.get(identity)
                runs[identity] = (run.status if run else "unavailable", tuple(verify_response(run.response, snapshot)) if run and run.response else ())
            ai_review = aggregate_reviews(snapshot, runs)

        status = "completed"
        if any(stage.status in {"failed", "partial", "unavailable", "skipped"} for stage in stages):
            status = "partial" if any(stage.status in {"partial", "unavailable", "skipped"} for stage in stages) else "failed"
        return ReviewResult(status, detail, snapshot, static_review, ai_review, tuple(stages), reviewer_runs)

    def _run_ruff(self, service: Any, detail: PullRequestDetail, stages: list[StageResult]) -> RuffReview:
        try:
            result = analyze_pull_request(service, detail, self.ruff)
        except Exception as exc:
            stages.append(StageResult("ruff", "failed", _safe_error(exc)))
            return RuffReview("failed")
        stages.append(StageResult("ruff", "completed" if result.status in {"completed", "no_supported_python"} else "partial" if result.status == "partial" else "failed"))
        return result

    def _run_bandit(self, service: Any, detail: PullRequestDetail, stages: list[StageResult]) -> BanditReview:
        try:
            result = analyze_pull_request_bandit(service, detail, self.bandit)
        except Exception as exc:
            stages.append(StageResult("bandit", "failed", _safe_error(exc)))
            return BanditReview("failed")
        stages.append(StageResult("bandit", "completed" if result.status in {"completed", "no_supported_python"} else "partial" if result.status == "partial" else "failed"))
        return result


def _static_context(review: UnifiedReview) -> list[dict[str, Any]]:
    return [{"analyzer": item.analyzer, "rule": item.rule_id, "path": item.file_path, "line": item.start_line, "message": item.message} for item in review.findings]


def _safe_error(exc: Exception) -> str:
    return str(exc)[:300] or exc.__class__.__name__
