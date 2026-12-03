"""Demo Lab page - Example cards for exploring different review patterns."""

from __future__ import annotations

import streamlit as st

from .components import pill, section_rule
from .mock_data import Repository, PullRequest, Review


def render_demo_lab_page(
    repositories: tuple[Repository, ...],
    pull_requests: tuple[PullRequest, ...],
    reviews: tuple[Review, ...],
) -> None:
    """Render the Demo Lab page with example PR cards.

    Args:
        repositories: Tuple of Repository objects
        pull_requests: Tuple of PullRequest objects
        reviews: Tuple of Review objects
    """
    # Introduction
    st.markdown(
        """
        <div style="margin-bottom: var(--rr-space-8);">
            <h1 style="font-size: var(--rr-text-3xl); font-weight: 600; color: var(--rr-text); margin: 0; letter-spacing: -0.02em;">
                Demo Lab
            </h1>
            <p style="font-size: var(--rr-text-lg); color: var(--rr-text-secondary); margin: var(--rr-space-2) 0 0 0; line-height: 1.5;">
                Explore example reviews with different finding patterns
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Example cards - matching the design spec
    examples = [
        {
            "title": "Example 1: Security-Heavy PR",
            "repo_pr": "reviewradar/api #184",
            "description": "Critical: 1, High: 1, Medium: 1",
            "findings": [
                ("SQL Injection", "Critical"),
                ("Hardcoded Secret", "High"),
                ("Insecure Defaults", "Medium"),
            ],
            "button_key": "demo_lab_pr184",
            "target_pr": ("northstar-labs/ledger-api", 184),
        },
        {
            "title": "Example 2: Architecture-Focused PR",
            "repo_pr": "reviewradar/core #203",
            "description": "High: 1, Medium: 1",
            "findings": [
                ("God Class", "High"),
                ("Circular Dependency", "Medium"),
            ],
            "button_key": "demo_lab_pr203",
            "target_pr": ("northstar-labs/ledger-api", 179),  # Using existing PR as proxy
        },
        {
            "title": "Example 3: Clean PR",
            "repo_pr": "reviewradar/docs #11",
            "description": "Clean",
            "findings": [
                ("No actionable findings detected", "success"),
            ],
            "button_key": "demo_lab_pr11",
            "target_pr": ("northstar-labs/atlas-cli", 11),
        },
    ]

    for example in examples:
        st.markdown(
            f"""
            <div class="rr-metric-card" style="padding: var(--rr-space-5); margin-bottom: var(--rr-space-5);">
                <div style="display: flex; align-items: flex-start; justify-content: space-between; gap: var(--rr-space-4); margin-bottom: var(--rr-space-4);">
                    <div>
                        <div style="font-size: var(--rr-text-lg); font-weight: 600; color: var(--rr-text); margin-bottom: var(--rr-space-1);">
                            {example["title"]}
                        </div>
                        <div style="font-size: var(--rr-text-sm); color: var(--rr-text-secondary);">
                            {example["repo_pr"]} · {example["description"]}
                        </div>
                    </div>
                </div>
                <div style="border-top: 1px solid var(--rr-border); padding-top: var(--rr-space-3); margin-bottom: var(--rr-space-4);">
            """,
            unsafe_allow_html=True,
        )

        # Findings badges
        for finding_name, severity in example["findings"]:
            if severity == "success":
                st.markdown(
                    f'<span class="rr-pill" style="color: var(--rr-success); border: 1px solid var(--rr-success);">{finding_name}</span>',
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    f'{pill(finding_name, severity)}',
                    unsafe_allow_html=True,
                )

        st.markdown(
            """
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Open Review button
        if st.button(
            "Open Review →",
            key=example["button_key"],
            use_container_width=True,
            type="primary",
        ):
            st.session_state.selected_pr = example["target_pr"]
            st.session_state.product_page = "Analyze Changes"
            st.rerun()

    section_rule()

    # Additional context
    st.markdown(
        """
        <div style="color: var(--rr-text-secondary); font-size: var(--rr-text-sm); line-height: 1.6;">
            <p><strong>About these examples:</strong> These three PRs showcase the range of review patterns ReviewRadar can detect:</p>
            <ul style="margin: var(--rr-space-3) 0; padding-left: var(--rr-space-5);">
                <li><strong>Security-Heavy (PR #184):</strong> Real-world vulnerability patterns including SQL injection, hardcoded secrets, and insecure configurations.</li>
                <li><strong>Architecture-Focused (PR #203):</strong> Structural issues like god classes and circular dependencies that affect maintainability.</li>
                <li><strong>Clean (PR #11):</strong> A PR that passes all checks with no actionable findings — demonstrating the clean state experience.</li>
            </ul>
            <p>Each "Open Review" button navigates to the <strong>Analyze Changes</strong> page with the corresponding PR pre-selected, showing the full finding detail view.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )