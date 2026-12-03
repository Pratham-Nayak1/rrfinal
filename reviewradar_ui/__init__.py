"""UI-only modules for the ReviewRadar 2.0 product prototype."""

from .components import (
    inject_product_styles,
    render_sidebar,
    render_page_header,
    metric_card,
    pill,
    finding_row,
    finding_detail,
    empty_state,
    section_rule,
    demo_notice,
    live_notice,
    safe_github_url,
)

from .overview import render_overview_page
from .model_performance import render_model_performance_page
from .demo_lab import render_demo_lab_page
from .about import render_about_page
from .pull_requests import render_pull_requests_page
from .reviews import render_review_page
from .settings import render_settings_page

__all__ = [
    # Components
    "inject_product_styles",
    "render_sidebar",
    "render_page_header",
    "metric_card",
    "pill",
    "finding_row",
    "finding_detail",
    "empty_state",
    "section_rule",
    "demo_notice",
    "live_notice",
    "safe_github_url",
    # Page renderers
    "render_overview_page",
    "render_model_performance_page",
    "render_demo_lab_page",
    "render_about_page",
    "render_pull_requests_page",
    "render_review_page",
    "render_settings_page",
]