"""ReviewRadar 2.0 product UI.

This is intentionally separate from ``app.py``. It uses illustrative data only;
live mode uses only read-only GitHub App requests.
"""

from __future__ import annotations

import streamlit as st

from reviewradar_github.config import GitHubConfig, GitHubConfigurationError
from reviewradar_github.errors import GitHubAPIError
from reviewradar_github.service import GitHubService
from reviewradar_ui.components import (
    inject_product_styles,
    render_sidebar,
    render_page_header,
    demo_notice,
    live_notice,
)
from reviewradar_ui.live_data import pull_requests_from_github, repositories_from_github
from reviewradar_ui.live_reviews import render_live_review_page
from reviewradar_ui.mock_data import get_pull_requests, get_repositories, get_reviews
from reviewradar_ui.pull_requests import render_pull_requests_page
from reviewradar_ui.reviews import render_review_page
from reviewradar_ui.settings import render_settings_page

# Import new page modules
from reviewradar_ui.overview import render_overview_page
from reviewradar_ui.model_performance import render_model_performance_page
from reviewradar_ui.demo_lab import render_demo_lab_page
from reviewradar_ui.about import render_about_page


NAV_ITEMS = ["Overview", "Analyze Changes", "Model Performance", "Demo Lab", "About", "Settings"]
DEMO_MODE = "DEMO"
LIVE_MODE = "LIVE"


def initialize_state() -> None:
    defaults = {
        "product_page": "Overview",
        "selected_repo": None,
        "selected_pr": None,
        "data_mode": DEMO_MODE,
        "github_connection": None,
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)


def main() -> None:
    st.set_page_config(
        page_title="ReviewRadar · Product Preview",
        page_icon="◈",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    initialize_state()
    inject_product_styles()

    try:
        config = GitHubConfig.from_env()
        config_error = None
    except GitHubConfigurationError as exc:
        config = GitHubConfig(None, None, None, None)
        config_error = str(exc)

    # Sidebar with navigation, mode toggle, and settings link
    def on_nav_change(page: str) -> None:
        st.session_state.product_page = page
        st.rerun()

    def on_mode_change(mode: str) -> None:
        st.session_state.data_mode = mode
        st.rerun()

    current_page = st.session_state.product_page
    data_mode = st.session_state.data_mode

    render_sidebar(
        nav_items=NAV_ITEMS,
        current_page=current_page,
        data_mode=data_mode,
        on_nav_change=on_nav_change,
        on_mode_change=on_mode_change,
    )

    # Handle Settings link click (since it's an anchor in the sidebar)
    # We need to check if user clicked Settings - but Streamlit sidebar uses buttons for nav
    # The settings link is an anchor, so we handle it via session state check

    service = st.session_state.get("github_service")
    if service is None or service.config.identity != config.identity:
        service = GitHubService(config)
        st.session_state.github_service = service

    query_installation_id = st.query_params.get("installation_id")
    if query_installation_id and not st.session_state.get("github_redirect_processed"):
        try:
            if config.app_configured:
                installation = service.connect(int(query_installation_id))
                st.session_state.github_connection = {
                    "status": "connected",
                    "installation_id": int(query_installation_id),
                    "account": installation.account,
                    "repository_selection": installation.repository_selection,
                }
                st.session_state.data_mode = LIVE_MODE
            else:
                st.session_state.github_connection = {
                    "status": "error",
                    "message": "GitHub App configuration is incomplete",
                }
        except (ValueError, GitHubAPIError):
            st.session_state.github_connection = {
                "status": "error",
                "message": "GitHub installation redirect could not be validated",
            }
        st.session_state.github_redirect_processed = query_installation_id
        if st.session_state.github_connection.get("status") == "connected":
            st.rerun()

    connection = st.session_state.get("github_connection") or {}
    live_requested = st.session_state.get("data_mode") == LIVE_MODE
    live_mode = live_requested and connection.get("status") == "connected"
    live_error: str | None = None

    if live_requested and not live_mode:
        repositories, pull_requests, reviews = (), (), ()
        live_error = "Connect the GitHub App installation from Settings before selecting GitHub live mode."
    elif live_mode:
        try:
            github_repositories = service.list_repositories()
            repositories = repositories_from_github(github_repositories)
            github_pull_requests = []
            for repository in github_repositories:
                github_pull_requests.extend(
                    service.list_open_pull_requests(repository.owner, repository.name)
                )
            pull_requests = pull_requests_from_github(tuple(github_pull_requests))
            reviews = ()
        except GitHubAPIError as exc:
            repositories, pull_requests, reviews = (), (), ()
            live_error = str(exc)
    else:
        repositories = get_repositories()
        pull_requests = get_pull_requests()
        reviews = get_reviews()

    # Render page header
    render_page_header(
        title=current_page,
        description=_get_page_description(current_page),
        context=_get_page_context(current_page),
        mode_pill=f"{data_mode} MODE",
    )

    # Mode notice
    if live_mode:
        live_notice()
    else:
        demo_notice()

    if config_error:
        st.warning(
            f"GitHub configuration needs attention: {config_error} Demo mode remains available."
        )

    if live_error:
        st.error("GitHub live mode is not ready. No demo records were substituted.")
        st.warning(live_error)
        if st.button("Open GitHub settings"):
            st.session_state.product_page = "Settings"
            st.rerun()
        if live_requested and not live_mode:
            return

    # Page routing
    if current_page == "Overview":
        render_overview_page(repositories, pull_requests, reviews)
    elif current_page == "Analyze Changes":
        render_pull_requests_page(repositories, pull_requests)
    elif current_page == "Model Performance":
        render_model_performance_page()
    elif current_page == "Demo Lab":
        render_demo_lab_page(repositories, pull_requests, reviews)
    elif current_page == "About":
        render_about_page()
    elif current_page == "Settings":
        render_settings_page(config, service, connection)
    elif current_page == "Review Detail":
        if live_mode:
            selected = st.session_state.get("selected_pr")
            if selected:
                available = {(pr.repository, pr.number) for pr in pull_requests}
                if selected not in available:
                    st.error(
                        "The selected pull request is not part of the authenticated GitHub data currently loaded."
                    )
                else:
                    owner, repo = str(selected[0]).split("/", 1)
                    try:
                        render_live_review_page(
                            service.get_pull_request_detail(owner, repo, int(selected[1])), service
                        )
                    except GitHubAPIError:
                        st.error("The selected pull request could not be retrieved from GitHub.")
            else:
                st.info("Choose a pull request from the live GitHub list first.")
        else:
            render_review_page(repositories, pull_requests, reviews)


def _get_page_description(page: str) -> str:
    """Get description for each page."""
    descriptions = {
        "Overview": "Your AI code review workspace — summary metrics and recent activity",
        "Analyze Changes": "Browse and analyze open pull requests across repositories",
        "Model Performance": "Model evaluation metrics, charts, and per-category breakdowns",
        "Demo Lab": "Explore example reviews with different finding patterns",
        "About": "Project description, architecture overview, and external links",
        "Settings": "Configure GitHub App installation and review settings",
        "Review Detail": "Detailed finding report for a pull request",
    }
    return descriptions.get(page, "")


def _get_page_context(page: str) -> dict | None:
    """Get context breadcrumb for pages that need it."""
    if page == "Review Detail":
        selected = st.session_state.get("selected_pr")
        if selected:
            repo_full, pr_num = selected
            return {"repo": repo_full, "pr": str(pr_num)}
    elif page == "Analyze Changes":
        # No specific PR context on the list page
        return None
    return None


if __name__ == "__main__":
    main()