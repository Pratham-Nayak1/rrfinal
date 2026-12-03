"""Pull request review report workspace."""

from __future__ import annotations

import streamlit as st
from html import escape

from .components import (
    finding_detail,
    metric_card,
    pill,
    render_page_header,
    section_rule,
)
from .mock_data import PullRequest, Repository, Review, review_for


def _selected_pr(pull_requests: tuple[PullRequest, ...]) -> PullRequest | None:
    selected = st.session_state.get("selected_pr")
    for pr in pull_requests:
        if selected == (pr.repository, pr.number):
            return pr
    return None


def _finding_counts(review: Review) -> dict[str, int]:
    counts = {severity: 0 for severity in ("Critical", "High", "Medium", "Low", "Informational")}
    for finding in review.findings:
        counts[finding.severity] = counts.get(finding.severity, 0) + 1
    return counts


def render_review_page(
    repositories: tuple[Repository, ...],
    pull_requests: tuple[PullRequest, ...],
    reviews: tuple[Review, ...]
) -> None:
    pr = _selected_pr(pull_requests)
    if pr is None:
        st.warning("Choose a pull request before opening a report.")
        if st.button("← Back to pull requests"):
            st.session_state.product_page = "Analyze Changes"
            st.rerun()
        return

    review = review_for(pr, reviews)

    # Back button
    if st.button("← Back to pull requests"):
        st.session_state.product_page = "Analyze Changes"
        st.rerun()

    # Header
    render_page_header(
        title=f"#{pr.number} · {pr.title}",
        description=f"{pr.repository} · {pr.author} · {pr.source_branch} → {pr.target_branch}",
        context={"branch": pr.source_branch, "sha": pr.head_sha[:7]},
        mode_pill=f"{st.session_state.get('data_mode', 'DEMO')} MODE",
    )

    # Meta
    st.html(
        f"""
        <div style="margin-bottom: var(--rr-space-6); display: flex; align-items: center; gap: var(--rr-space-4); color: var(--rr-text-secondary); font-size: var(--rr-text-sm);">
            <div>Analyzed: {review.analyzed_at}</div>
            {pill(review.status, 'slate')}
        </div>
        """
    )

    # Finding summary cards
    st.subheader("Finding summary")
    counts = _finding_counts(review)
    cols = st.columns(5)
    for col, severity in zip(cols, counts):
        with col:
            metric_card(severity, str(counts[severity]))

    # Findings table/list
    section_rule()
    st.subheader("Findings")

    if not review.findings:
        st.info("No findings were recorded for this review.")
    else:
        # Category grouping
        categories = ("Bug and Security", "Architecture and Maintainability", "Static Analysis")

        # Initialize session state for expansion
        if "expanded_finding" not in st.session_state:
            st.session_state.expanded_finding = None

        for category in categories:
            category_findings = [f for f in review.findings if f.category == category]
            if not category_findings:
                continue

            st.markdown(f"### {category}")
            for finding in category_findings:
                # Finding row (clickable)
                is_expanded = st.session_state.expanded_finding == finding.id

                # Custom HTML row for interaction
                row_key = f"finding-{finding.id}"

                # Use a button to toggle expansion
                if st.button(
                    f"{finding.severity} · {finding.title} · {finding.path}",
                    key=row_key,
                    use_container_width=True
                ):
                    st.session_state.expanded_finding = finding.id if not is_expanded else None
                    st.rerun()

                if is_expanded:
                    finding_detail(finding)

    # Diff/Source tabs
    section_rule()
    tab1, tab2 = st.tabs(["Diff", "Source Files"])
    with tab1:
        st.code(review.diff, language="diff")
    with tab2:
        for path, source in review.source_files:
            with st.expander(f"File: {path}"):
                st.code(source, language="python")

    # Limitations
    st.markdown("<br>", unsafe_allow_html=True)
    st.subheader("Analysis limitations")
    for limitation in review.limitations:
        st.markdown(f"- {limitation}")
