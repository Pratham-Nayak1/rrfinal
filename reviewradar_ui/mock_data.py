"""Illustrative product data kept separate from Streamlit rendering code."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Repository:
    name: str
    owner: str
    visibility: str
    language: str
    default_branch: str
    last_activity: str
    open_prs: int | None
    description: str
    url: str = ""
    source: str = "demo"

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"


@dataclass(frozen=True)
class PullRequest:
    number: int
    repository: str
    title: str
    author: str
    source_branch: str
    target_branch: str
    changed_files: int
    additions: int
    deletions: int
    updated: str
    status: str
    head_sha: str
    url: str = ""
    source: str = "demo"


@dataclass(frozen=True)
class Finding:
    category: str
    title: str
    severity: str
    confidence: str
    path: str
    lines: str
    evidence: str
    explanation: str
    impact: str
    suggested_fix: str
    suggested_test: str
    source: str
    verification: str


@dataclass(frozen=True)
class Review:
    repository: str
    pr_number: int
    title: str
    status: str
    analyzed_at: str
    findings: tuple[Finding, ...]
    skipped_files: tuple[str, ...]
    limitations: tuple[str, ...]
    source_files: tuple[tuple[str, str], ...] = ()
    diff: str = ""


def get_repositories() -> tuple[Repository, ...]:
    return (
        Repository("ledger-api", "northstar-labs", "Private", "Python", "main", "12 min ago", 3, "Payments and reconciliation services."),
        Repository("signal-worker", "orbit-tools", "Public", "Python", "trunk", "38 min ago", 1, "Scheduled event processing and alerts."),
        Repository("atlas-cli", "northstar-labs", "Private", "Python", "main", "2 hours ago", 0, "Developer tooling for internal data workflows."),
        Repository("docs-site", "orbit-tools", "Public", "JavaScript", "main", "Yesterday", 2, "Product documentation and examples."),
    )


def get_pull_requests() -> tuple[PullRequest, ...]:
    return (
        PullRequest(184, "northstar-labs/ledger-api", "Harden webhook signature validation", "maya.chen", "security/webhook-signatures", "main", 4, 86, 21, "12 min ago", "Completed", "8f3a1c2"),
        PullRequest(179, "northstar-labs/ledger-api", "Move invoice retries behind a policy object", "david.kim", "refactor/retry-policy", "main", 12, 244, 118, "1 hour ago", "Analyzing", "aa19c40"),
        PullRequest(73, "orbit-tools/signal-worker", "Add bounded concurrency for alert fan-out", "sana.patel", "feat/bounded-alert-fanout", "trunk", 7, 132, 39, "38 min ago", "Partial", "c4410de"),
        PullRequest(71, "orbit-tools/signal-worker", "Refresh dependency pins", "eli.roberts", "chore/refresh-pins", "trunk", 2, 18, 11, "Yesterday", "Not analyzed", "9dd72ab"),
        PullRequest(42, "orbit-tools/docs-site", "Document the new API pagination contract", "noah.wu", "docs/pagination", "main", 3, 76, 4, "Yesterday", "Failed", "d0f6ae1"),
        PullRequest(11, "northstar-labs/atlas-cli", "Clarify config loading defaults", "ravi.singh", "docs/config-defaults", "main", 1, 8, 2, "Today, 08:04", "Completed", "4b7c2de"),
    )


def get_reviews() -> tuple[Review, ...]:
    return (
        Review(
            "northstar-labs/ledger-api", 184, "Harden webhook signature validation", "Completed", "Today, 10:42",
            (
                Finding("Bug and Security", "Replay protection is not enforced for accepted signatures", "High", "High", "ledger/webhooks.py", "L58–L71", "The request timestamp is parsed but never compared with the configured tolerance window.", "A valid signed payload can be replayed after the original delivery because freshness is not part of the acceptance decision.", "Duplicate payment events could be accepted by downstream handlers.", "Reject signatures whose timestamp falls outside the configured tolerance and make the tolerance explicit in configuration.", "Add a test for an otherwise valid signature outside the replay window.", "Bug and Security Reviewer", "Verified"),
                Finding("Static Analysis", "Broad exception masks malformed signature input", "Medium", "High", "ledger/webhooks.py", "L91–L94", "`except Exception` catches parsing and application errors in the same branch.", "The handler can turn unexpected failures into a generic unauthorized response, hiding operational defects.", "Debugging and alerting become less reliable while malformed input is harder to distinguish from server faults.", "Catch the signature parsing exception explicitly and let unexpected failures reach the error boundary.", "Test malformed headers separately from an internal parser failure.", "Bandit / Ruff adapter", "Partially verified"),
                Finding("Architecture and Maintainability", "Verification policy is embedded in the request handler", "Low", "Medium", "ledger/webhooks.py", "L34–L56", "The handler owns header parsing, timestamp policy, digest comparison, and response mapping.", "Security policy will be harder to reuse consistently for future webhook providers.", "New integrations may duplicate policy logic and drift in their security behavior.", "Extract a small provider-neutral verifier with a focused input/output contract.", "Add contract tests for valid, stale, malformed, and mismatched signatures.", "Architecture and Maintainability Reviewer", "Unverified"),
            ),
            ("generated/client.py",),
            ("Generated client files were skipped from AI context.", "No repository checkout or live tool execution occurred in this prototype."),
            (("ledger/webhooks.py", "def verify_signature(request):\n    timestamp = request.headers['X-Signature-Timestamp']\n    return check_signature(request, timestamp)\n"),),
            "@@ -1,3 +1,4 @@\n+timestamp = request.headers['X-Signature-Timestamp']\n return check_signature(request, timestamp)\n",
        ),
        Review(
            "orbit-tools/signal-worker", 73, "Add bounded concurrency for alert fan-out", "Partial", "Today, 09:18",
            (
                Finding("Bug and Security", "Cancellation can leave an alert task unobserved", "Medium", "Medium", "signal/fanout.py", "L112–L126", "The gather call is configured with `return_exceptions=True` but its results are not inspected.", "A cancellation or transport error may be converted into a result that the caller treats as success.", "Some recipients may not receive an alert while the job is marked complete.", "Inspect gathered results and persist an explicit partial-delivery state.", "Add a cancellation test that asserts the job remains retryable.", "Bug and Security Reviewer", "Partially verified"),
            ),
            ("fixtures/large_payload.json",),
            ("Bandit did not complete before the illustrative analysis window ended.", "Large fixture context was truncated."),
        ),
        Review(
            "orbit-tools/docs-site", 42, "Document the new API pagination contract", "Failed", "Yesterday, 16:04",
            (),
            ("docs/generated/api.json",),
            ("Analysis failed before all checks completed.", "No findings should be inferred from this failed analysis."),
        ),
        Review(
            "northstar-labs/atlas-cli", 11, "Clarify config loading defaults", "Completed", "Today, 08:04",
            (), (), ("All configured checks completed without actionable findings.",),
            (("atlas/config.py", "DEFAULT_TIMEOUT = 30\n\ndef load_config(raw):\n    return raw or {}\n"),),
            "@@ -1,2 +1,4 @@\n+DEFAULT_TIMEOUT = 30\n+\n def load_config(raw):\n",
        ),
    )


def review_for(pr: PullRequest, reviews: tuple[Review, ...]) -> Review:
    for review in reviews:
        if review.repository == pr.repository and review.pr_number == pr.number:
            return review
    return Review(pr.repository, pr.number, pr.title, pr.status, "Not available", (), (), ("Analysis has not run yet.",))
