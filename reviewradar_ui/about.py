"""About page - Honest description, architecture overview, and external links."""

from __future__ import annotations

import streamlit as st

from .components import section_rule


def render_about_page() -> None:
    """Render the About page with project description, demo info, architecture, and links."""
    st.markdown(
        """
        <div style="margin-bottom: var(--rr-space-8);">
            <h1 style="font-size: var(--rr-text-3xl); font-weight: 600; color: var(--rr-text); margin: 0; letter-spacing: -0.02em;">
                About ReviewRadar
            </h1>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # What ReviewRadar is
    st.markdown(
        """
        <div style="margin-bottom: var(--rr-space-8); line-height: 1.7; color: var(--rr-text-secondary);">
            <p style="font-size: var(--rr-text-base); margin-bottom: var(--rr-space-4);">
                ReviewRadar is an AI-assisted code review platform that combines static analysis
                (Ruff, Bandit) with LLM-based reasoning to catch bugs, security issues, and architectural
                problems in pull requests.
            </p>
            <p style="font-size: var(--rr-text-base); margin-bottom: var(--rr-space-4);">
                The platform orchestrates multiple specialized reviewers — each focused on a specific
                domain like security, architecture, or code quality — and applies a verification step
                to reduce false positives before presenting findings to developers.
            </p>
            <p style="font-size: var(--rr-text-base); margin-bottom: 0;">
                This is a functional prototype demonstrating the review workspace UI and orchestration logic.
                The backend analyzers and AI reviewers are real implementations; the demo mode uses
                deterministic fixtures for consistent, reproducible demonstrations.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    section_rule()

    # What this demo shows
    st.markdown(
        """
        <h2 style="font-size: var(--rr-text-xl); font-weight: 600; color: var(--rr-text); margin-bottom: var(--rr-space-4);">
            What this demo shows
        </h2>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        """
        <div style="color: var(--rr-text-secondary); line-height: 1.8; font-size: var(--rr-text-base);">
            <ul style="margin: 0; padding-left: var(--rr-space-5);">
                <li style="margin-bottom: var(--rr-space-3);">
                    <strong>Deterministic mock reviews</strong> — no live GitHub or LLM calls required.
                    All data is sourced from local fixtures for reliable, fast demonstrations.
                </li>
                <li style="margin-bottom: var(--rr-space-3);">
                    <strong>Three example PRs</strong> showcasing different finding patterns:
                    <ul style="margin: var(--rr-space-2) 0 0 var(--rr-space-4); padding-left: var(--rr-space-4);">
                        <li>Security-heavy (PR #184): 1 Critical, 1 High, 1 Medium</li>
                        <li>Architecture-focused (PR #203): 1 High, 1 Medium</li>
                        <li>Clean (PR #11): 0 actionable findings</li>
                    </ul>
                </li>
                <li style="margin-bottom: var(--rr-space-3);">
                    <strong>Full review workspace</strong> — sidebar navigation, PR list with filters,
                    master/detail review view, finding tables with expandable details, and metric dashboards.
                </li>
                <li style="margin-bottom: 0;">
                    <strong>Verification badges are simulated</strong> and have not been independently confirmed.
                    This prototype demonstrates the UX pattern; production verification would require
                    human-in-the-loop or automated validation pipelines.
                </li>
            </ul>
        </div>
        """,
        unsafe_allow_html=True,
    )

    section_rule()

    # Architecture overview
    st.markdown(
        """
        <h2 style="font-size: var(--rr-text-xl); font-weight: 600; color: var(--rr-text); margin-bottom: var(--rr-space-4);">
            Architecture
        </h2>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        """
        <div style="color: var(--rr-text-secondary); line-height: 1.8; font-size: var(--rr-text-base);">
            <p style="margin-bottom: var(--rr-space-4);">ReviewRadar is organized into focused modules:</p>
            <ul style="margin: 0; padding-left: var(--rr-space-5);">
                <li style="margin-bottom: var(--rr-space-2);"><strong>reviewradar_ui</strong> — Streamlit product UI (this app), design system, and page components</li>
                <li style="margin-bottom: var(--rr-space-2);"><strong>reviewradar_ai</strong> — Review orchestration, adjudication, provider abstraction, and verification</li>
                <li style="margin-bottom: var(--rr-space-2);"><strong>reviewradar_analysis</strong> — Static analysis wrappers (Ruff, Bandit) with unified output schemas</li>
                <li style="margin-bottom: var(--rr-space-2);"><strong>reviewradar_github</strong> — GitHub App integration (read-only): installation, tokens, repositories, PRs, diffs</li>
                <li style="margin-bottom: 0;"><strong>reviewradar_evaluation</strong> — Benchmarking, calibration, and model performance evaluation</li>
            </ul>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Architecture diagram placeholder
    st.markdown(
        """
        <div style="margin-top: var(--rr-space-6); padding: var(--rr-space-5); background: var(--rr-panel); border: 1px solid var(--rr-border); border-radius: var(--rr-radius-lg);">
            <div style="display: flex; align-items: center; justify-content: center; gap: var(--rr-space-4); flex-wrap: wrap; color: var(--rr-text-tertiary); font-family: var(--rr-font-mono); font-size: var(--rr-text-sm);">
                <div style="background: var(--rr-bg); border: 1px solid var(--rr-border); border-radius: var(--rr-radius-md); padding: var(--rr-space-2) var(--rr-space-3);">GitHub App</div>
                <span style="color: var(--rr-accent);">→</span>
                <div style="background: var(--rr-bg); border: 1px solid var(--rr-border); border-radius: var(--rr-radius-md); padding: var(--rr-space-2) var(--rr-space-3);">reviewradar_github</div>
                <span style="color: var(--rr-accent);">→</span>
                <div style="background: var(--rr-bg); border: 1px solid var(--rr-border); border-radius: var(--rr-radius-md); padding: var(--rr-space-2) var(--rr-space-3);">reviewradar_ai (Orchestrator)</div>
                <span style="color: var(--rr-accent);">→</span>
                <div style="background: var(--rr-bg); border: 1px solid var(--rr-border); border-radius: var(--rr-radius-md); padding: var(--rr-space-2) var(--rr-space-3);">reviewradar_analysis</div>
                <br><br>
                <span style="color: var(--rr-text-tertiary);">└── Ruff (style, bugs) ──┐</span><br>
                <span style="color: var(--rr-text-tertiary);">└── Bandit (security) ──┘</span><br>
                <span style="color: var(--rr-accent);">→</span>
                <div style="background: var(--rr-bg); border: 1px solid var(--rr-border); border-radius: var(--rr-radius-md); padding: var(--rr-space-2) var(--rr-space-3);">Adjudication & Verification</div>
                <span style="color: var(--rr-accent);">→</span>
                <div style="background: var(--rr-bg); border: 1px solid var(--rr-border); border-radius: var(--rr-radius-md); padding: var(--rr-space-2) var(--rr-space-3);">reviewradar_ui (Product)</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    section_rule()

    # External links
    st.markdown(
        """
        <h2 style="font-size: var(--rr-text-xl); font-weight: 600; color: var(--rr-text); margin-bottom: var(--rr-space-4);">
            Links
        </h2>
        """,
        unsafe_allow_html=True,
    )

    col1, col2, col3 = st.columns(3)

    with col1:
        if st.button(
            "GitHub Repository",
            use_container_width=True,
            type="secondary",
        ):
            st.write("Would open: https://github.com/your-org/reviewradar")

    with col2:
        if st.button(
            "Documentation",
            use_container_width=True,
            type="secondary",
        ):
            st.write("Would open: https://docs.reviewradar.example")

    with col3:
        if st.button(
            "Report an Issue",
            use_container_width=True,
            type="secondary",
        ):
            st.write("Would open: https://github.com/your-org/reviewradar/issues")

    st.markdown(
        """
        <div style="margin-top: var(--rr-space-6); padding: var(--rr-space-4); background: var(--rr-accent-muted); border: 1px solid var(--rr-border); border-radius: var(--rr-radius-lg); color: var(--rr-text-secondary); font-size: var(--rr-text-sm);">
            <strong>Note:</strong> External links are placeholder buttons in this demo. In a production deployment,
            these would link to the actual project repository, documentation site, and issue tracker.
        </div>
        """,
        unsafe_allow_html=True,
    )