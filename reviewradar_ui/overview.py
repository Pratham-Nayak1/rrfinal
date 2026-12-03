"""Overview page - Hero welcome, summary metrics, and recent review activity."""

from __future__ import annotations

import streamlit as st

from .components import metric_card, pill, section_rule, empty_state
from .mock_data import Repository, PullRequest, Review


def render_overview_page(
    repositories: tuple[Repository, ...],
    pull_requests: tuple[PullRequest, ...],
    reviews: tuple[Review, ...],
) -> None:
    """Render the Overview page with hero section, metric cards, and recent reviews.

    Args:
        repositories: Tuple of Repository objects
        pull_requests: Tuple of PullRequest objects
        reviews: Tuple of Review objects
    """
    # Hero section
    st.markdown(
        """
        <div style="margin-bottom: var(--rr-space-8);">
            <h1 style="font-size: var(--rr-text-3xl); font-weight: 600; color: var(--rr-text); margin: 0; letter-spacing: -0.02em;">
                Welcome back
            </h1>
            <p style="font-size: var(--rr-text-lg); color: var(--rr-text-secondary); margin: var(--rr-space-2) 0 0 0; line-height: 1.5;">
                Your AI code review workspace
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 4 Metric cards
    col1, col2, col3, col4 = st.columns(4)

    # Calculate metrics from data
    reviews_this_week = len(reviews)
    prs_analyzed_this_month = len([pr for pr in pull_requests if pr.status in ("Completed", "Partial", "Analyzing")])
    total_reviews = len(reviews)
    clean_reviews = len([r for r in reviews if r.status == "Completed" and len(r.findings) == 0])
    clean_rate = f"{(clean_reviews / total_reviews * 100):.0f}%" if total_reviews > 0 else "0%"
    avg_time = "3.2m"

    with col1:
        metric_card("Reviews this week", str(reviews_this_week), icon="📊", trend="+12%")
    with col2:
        metric_card("PRs analyzed this month", str(prs_analyzed_this_month), icon="🔍", trend="+8%")
    with col3:
        metric_card("Clean rate", clean_rate, icon="✨", trend="+2%")
    with col4:
        metric_card("Avg time per review", avg_time, icon="⏱️", trend="-0.3m")

    section_rule()

    # Recent Review Activity
    st.markdown(
        """
        <h2 style="font-size: var(--rr-text-xl); font-weight: 600; color: var(--rr-text); margin-bottom: var(--rr-space-4);">
            Recent Review Activity
        </h2>
        """,
        unsafe_allow_html=True,
    )

    # Sort reviews by analyzed_at (most recent first) and take top 2
    recent_reviews = sorted(reviews, key=lambda r: r.analyzed_at, reverse=True)[:2]

    if not recent_reviews:
        empty_state(
            "No recent reviews",
            "Completed reviews will appear here once analysis runs.",
        )
        return

    for review in recent_reviews:
        finding_count = len(review.findings)
        critical_count = len([f for f in review.findings if f.severity == "Critical"])
        high_count = len([f for f in review.findings if f.severity == "High"])
        medium_count = len([f for f in review.findings if f.severity == "Medium"])

        # Build severity badges
        severity_badges = []
        if critical_count:
            severity_badges.append(pill(f"Critical: {critical_count}", "critical"))
        if high_count:
            severity_badges.append(pill(f"High: {high_count}", "high"))
        if medium_count:
            severity_badges.append(pill(f"Medium: {medium_count}", "medium"))

        severity_html = " ".join(severity_badges) if severity_badges else pill("Clean", "success")

        # Clickable card using a button
        card_html = f"""
        <div class="rr-metric-card" style="cursor: pointer; padding: var(--rr-space-4); margin-bottom: var(--rr-space-3);">
            <div style="display: flex; align-items: flex-start; justify-content: space-between; gap: var(--rr-space-4);">
                <div style="flex: 1;">
                    <div style="font-size: var(--rr-text-base); font-weight: 600; color: var(--rr-text); margin-bottom: var(--rr-space-1);">
                        #{review.pr_number} · {review.title}
                    </div>
                    <div style="font-size: var(--rr-text-sm); color: var(--rr-text-secondary); margin-bottom: var(--rr-space-2);">
                        {review.repository} · {review.analyzed_at}
                    </div>
                    <div style="display: flex; flex-wrap: wrap; gap: var(--rr-space-2);">
                        {severity_html}
                    </div>
                </div>
                <div style="font-size: var(--rr-text-xs); color: var(--rr-text-tertiary); white-space: nowrap;">
                    {finding_count} finding{'s' if finding_count != 1 else ''}
                </div>
            </div>
        </div>
        """
        st.markdown(card_html, unsafe_allow_html=True)

        # Hidden button for click handling
        if st.button(
            "",
            key=f"recent_review_{review.repository}_{review.pr_number}",
            use_container_width=True,
        ):
            st.session_state.selected_pr = (review.repository, review.pr_number)
            st.session_state.product_page = "Analyze Changes"
            st.rerun()

    # View all link
    st.markdown(
        """
        <div style="text-align: center; margin-top: var(--rr-space-4);">
            <a href="#" onclick="return false;" style="color: var(--rr-accent); font-weight: 500; font-size: var(--rr-text-sm);">
                View all reviews →
            </a>
        </div>
        """,
        unsafe_allow_html=True,
    )