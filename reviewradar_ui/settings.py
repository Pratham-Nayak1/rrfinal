"""Settings and future GitHub installation workspace."""

from __future__ import annotations

import streamlit as st
from html import escape

from reviewradar_github.config import GitHubConfig
from reviewradar_github.errors import GitHubAPIError
from reviewradar_github.service import GitHubService

from .components import pill, render_page_header, section_rule


def render_settings_page(config: GitHubConfig, service: GitHubService, connection: dict[str, object] | None) -> None:
    # Header
    render_page_header(
        title="Settings & GitHub",
        description="Connect a GitHub App installation with read-only access to repositories and pull requests.",
        context={"repo": "Workspace / settings"},
        mode_pill=f"{st.session_state.get('data_mode', 'DEMO')} MODE",
    )

    # Panels
    col_left, col_right = st.columns([1.2, 1])

    with col_left:
        status = "Connected" if connection and connection.get("status") == "connected" else "Not connected"
        kind = "success" if status == "Connected" else "slate"
        detail = "GitHub repository data can be retrieved read-only." if status == "Connected" else "No repository data is being fetched until an installation is validated."

        st.html(
            f"""
            <div class="rr-panel" style="background: var(--rr-panel); border: 1px solid var(--rr-border); border-radius: var(--rr-radius-lg); padding: var(--rr-space-5); margin-bottom: var(--rr-space-5);">
                <div style="font-size: var(--rr-text-xs); font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; color: var(--rr-text-tertiary); margin-bottom: var(--rr-space-2);">GitHub App connection</div>
                <div style="margin-bottom: var(--rr-space-3);">{pill(status, kind)}</div>
                <div style="font-size: var(--rr-text-sm); color: var(--rr-text-secondary); line-height: 1.5;">{escape(detail)}</div>
            </div>
            """
        )

        if config.installation_url():
            st.link_button("Install GitHub App", config.installation_url(), use_container_width=True)
        else:
            st.button("Install GitHub App · configure slug first", disabled=True, use_container_width=True)

    with col_right:
        configuration = "Configured" if config.app_configured else "Configuration required"
        config_kind = "success" if config.app_configured else "warning"
        missing = ", ".join(config.missing()) or "none"

        st.html(
            f"""
            <div class="rr-panel" style="background: var(--rr-panel); border: 1px solid var(--rr-border); border-radius: var(--rr-radius-lg); padding: var(--rr-space-5); margin-bottom: var(--rr-space-5);">
                <h3 style="font-size: var(--rr-text-lg); font-weight: 600; color: var(--rr-text); margin: 0 0 var(--rr-space-3) 0;">Configuration</h3>
                <div style="margin-bottom: var(--rr-space-3);">{pill(configuration, config_kind)}</div>
                <div style="font-size: var(--rr-text-xs); color: var(--rr-text-tertiary); font-family: var(--rr-font-mono); margin-bottom: var(--rr-space-1);">Missing: {escape(missing)}</div>
                <div style="font-size: var(--rr-text-xs); color: var(--rr-text-tertiary); font-family: var(--rr-font-mono);">API: {escape(config.api_version)}</div>
            </div>
            """
        )

    section_rule()

    # Installation validation
    st.subheader("Installation validation")
    default_id = str(connection.get("installation_id")) if connection and connection.get("installation_id") else (str(config.installation_id) if config.installation_id else "")
    installation_id = st.text_input("Installation ID", value=default_id, help="The redirect normally supplies installation_id. A local environment-variable fallback is also supported.")

    if st.button("Validate installation", type="primary", disabled=not config.app_configured):
        try:
            parsed_id = int(installation_id)
            installation = service.connect(parsed_id)
            st.session_state.github_connection = {"status": "connected", "installation_id": parsed_id, "account": installation.account, "repository_selection": installation.repository_selection}
            st.success("GitHub App installation validated. Tokens remain server-side in memory.")
            st.rerun()
        except (ValueError, GitHubAPIError) as exc:
            st.session_state.github_connection = {"status": "error", "message": str(exc)}
            st.error("The GitHub App installation could not be validated. Check the installation ID and read-only permissions.")

    section_rule()

    # Permissions
    st.subheader("Read-only permissions")
    st.markdown("- Repository metadata: read\n- Contents: read\n- Pull requests: read\n- Webhooks: not implemented in Phase 2")
    st.info("No comments, approvals, merges, pushes, or repository modifications are implemented. GitHub credentials are never sent to the browser or stored on disk.")
