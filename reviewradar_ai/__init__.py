"""Offline-first, provider-neutral AI review foundation."""

from .aggregation import aggregate_reviews
from .adjudication import (
    AbstentionJudgment,
    AdjudicationRecord,
    Annotation,
    IndependentFinding,
    generate_blinded_packet,
    generate_corpus_blinded_packet,
    generate_evaluation_report,
    submit_annotation,
    write_blinded_packet,
    write_evaluation_report,
)
from .benchmark import run_benchmark
from .context import ContextLimits, build_context, build_snapshot
from .campaign import CampaignSubmission, GroundTruthAssessment, build_campaign_packages, campaign_progress, generate_campaign_report, preserve_and_import_submission, write_campaign_packages, write_campaign_report
from .corpus import CORPUS, blinded_corpus_packet, materialize_corpus, validate_corpus, write_corpus_report
from .identity import BlobIdentity, BlobIdentityStatus, compute_git_blob_sha, verify_blob_identity
from .dry_run import run_dry_run, write_dry_run_report
from .contracts import (
    AggregatedReview,
    Finding,
    FindingVerification,
    ReviewerIdentity,
    ReviewRequest,
    ReviewResponse,
    ReviewSnapshot,
    SnapshotIdentity,
    VerificationStatus,
)
from .orchestration import ReviewOrchestrator, ReviewResult, StageResult
from .provider import FakeProvider, OpenRouterProvider, ProviderError, ProviderRateLimited, ProviderTimeout
from .reviewers import ArchitectureReviewer, BugSecurityReviewer
from .verification import verify_response

__all__ = [
    "AggregatedReview",
    "ArchitectureReviewer",
    "BugSecurityReviewer",
    "BlobIdentity",
    "BlobIdentityStatus",
    "ContextLimits",
    "FakeProvider",
    "OpenRouterProvider",
    "Finding",
    "FindingVerification",
    "ProviderError",
    "ProviderRateLimited",
    "ProviderTimeout",
    "ReviewOrchestrator",
    "ReviewResult",
    "ReviewRequest",
    "ReviewResponse",
    "ReviewSnapshot",
    "ReviewerIdentity",
    "StageResult",
    "SnapshotIdentity",
    "VerificationStatus",
    "aggregate_reviews",
    "AbstentionJudgment",
    "AdjudicationRecord",
    "Annotation",
    "IndependentFinding",
    "build_context",
    "build_snapshot",
    "CampaignSubmission",
    "GroundTruthAssessment",
    "build_campaign_packages",
    "campaign_progress",
    "generate_campaign_report",
    "preserve_and_import_submission",
    "CORPUS",
    "blinded_corpus_packet",
    "compute_git_blob_sha",
    "run_benchmark",
    "materialize_corpus",
    "validate_corpus",
    "write_corpus_report",
    "write_campaign_packages",
    "write_campaign_report",
    "generate_blinded_packet",
    "generate_corpus_blinded_packet",
    "generate_evaluation_report",
    "submit_annotation",
    "write_blinded_packet",
    "write_evaluation_report",
    "verify_blob_identity",
    "verify_response",
    "run_dry_run",
    "write_dry_run_report",
]
