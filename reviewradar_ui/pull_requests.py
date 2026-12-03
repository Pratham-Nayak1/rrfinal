"""Pull request listing workspace."""

from __future__ import annotations

import streamlit as st
from html import escape

from .components import (
    empty_state,
    pill,
    render_page_header,
    section_rule,
)
from .mock_data import PullRequest, Repository


STATUSES = ["All statuses", "Not analyzed", "Queued", "Analyzing", "Completed", "Partial", "Failed"]


# Map PR status to pill kinds
STATUS_PILL_MAP = {
    "Not analyzed": "slate",
    "Queued": "pending",
    "Analyzing": "info",
    "Completed": "success",
    "Partial": "warning",
    "Failed": "critical",
}


def _render_pr_row(pr: PullRequest) -> None:
    """Render a single PR row with design system styling."""
    status_kind = STATUS_PILL_MAP.get(pr.status, "default")
    status_badge = pill(pr.status, status_kind)

    # Calculate severity summary
    from .mock_data import review_for, get_reviews
    review = review_for(pr, get_reviews())

    severity_counts = {}
    for finding in review.findings:
        severity_counts[finding.severity] = severity_counts.get(finding.severity, 0) + 1

    severity_summary = ""
    if severity_counts:
        # Construct summary string like [Critical: 1, High: 1]
        summary_parts = [f"{sev}: {count}" for sev, count in severity_counts.items()]
        severity_summary = f"[{', '.join(summary_parts)}]"

    meta = f"{pr.source_branch} → {pr.target_branch} · {pr.changed_files} files · +{pr.additions} / -{pr.deletions} · updated {pr.updated}"

    # Use container for row with hover effect
    with st.container():
        st.html(
            f"""
            <div class="rr-pr-row" style="background: var(--rr-panel); border: 1px solid var(--rr-border); border-radius: var(--rr-radius-lg); padding: var(--rr-space-4); margin-bottom: var(--rr-space-3); transition: all var(--rr-transition-fast);">
                <div style="display: flex; align-items: flex-start; justify-content: space-between; gap: var(--rr-space-4); margin-bottom: var(--rr-space-2);">
                    <h3 style="margin: 0; font-size: var(--rr-text-lg); font-weight: 600; color: var(--rr-text);">
                        #{escape(str(pr.number))} · {escape(pr.title)}
                        <span style="font-size: var(--rr-text-sm); font-weight: 500; color: var(--rr-accent); margin-left: var(--rr-space-2);">{escape(severity_summary)}</span>
                    </h3>
                    <div style="flex-shrink: 0;">{status_badge}</div>
                </div>
                <div style="color: var(--rr-text-secondary); font-size: var(--rr-text-sm); margin-bottom: var(--rr-space-1); font-family: var(--rr-font-mono);">
                    {escape(pr.repository)} · {escape(pr.author)} · {escape(meta)}
                </div>
            </div>
            """
        )
        # Handle interaction via button below container
        if st.button(f"Open review report · #{pr.number}", key=f"pr-{pr.repository}-{pr.number}", use_container_width=True):
            st.session_state.selected_pr = (pr.repository, pr.number)
            st.session_state.product_page = "Review Detail"
            st.rerun()


def render_pull_requests_page(repositories: tuple[Repository, ...], pull_requests: tuple[PullRequest, ...]) -> None:
    # Page header with design system styling
    render_page_header(
        title="Pull requests",
        description="Review open work across the repositories in this illustrative workspace.",
        context={"repo": "Workspace / pull requests"},
        mode_pill="DEMO MODE" if st.session_state.get("data_mode") == "DEMO" else "LIVE MODE",
    )

    # Filter row
    repo_options = ["All repositories", *[repo.full_name for repo in repositories]]
    selected_repo = st.session_state.get("selected_repo") or "All repositories"
    if selected_repo not in repo_options:
        selected_repo = "All repositories"

    col1, col2, col3 = st.columns([1.25, 1.5, 1])
    with col1:
        repo_filter = st.selectbox("Repository", repo_options, index=repo_options.index(selected_repo))
        st.session_state.selected_repo = repo_filter
    with col2:
        query = st.text_input("Search pull requests", placeholder="Search title or number", label_visibility="collapsed")
    with col3:
        status_filter = st.selectbox("Status", STATUSES, label_visibility="collapsed")

    # Filter pull requests
    visible = tuple(
        pr for pr in pull_requests
        if (repo_filter == "All repositories" or pr.repository == repo_filter)
        and (not query or query.lower() in pr.title.lower() or query.strip().lstrip("#") in str(pr.number))
        and (status_filter == "All statuses" or pr.status == status_filter)
    )
    is_live = bool(visible and visible[0].source == "github")

    # Results count
    mode_text = "GitHub data; review engine not yet connected" if is_live else "all states are mock analysis states"
    st.html(
        f'<p style="color: var(--rr-text-tertiary); font-size: var(--rr-text-sm); font-family: var(--rr-font-mono); margin-top: var(--rr-space-3); margin-bottom: var(--rr-space-4);">'
        f'{len(visible)} open pull requests · {escape(mode_text)}</p>'
    )

    section_rule()

    if not visible:
        empty_state("No pull requests match", "Clear a filter or search for a different title or number.")
        return

    # Render PR rows
    for pr in visible:
        _render_pr_row(pr)
