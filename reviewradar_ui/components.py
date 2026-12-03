"""ReviewRadar 2.0 Design System - CSS Variables and Core Components."""

from __future__ import annotations

import re
import streamlit as st
from html import escape
from typing import Callable, Any
from urllib.parse import urlparse


# =============================================================================
# URL VALIDATION
# =============================================================================

# Allow only https://github.com or https://www.github.com with optional :443 port
GITHUB_URL_PATTERN = re.compile(
    r"^https://(?:www\.)?github\.com(?::443)?(?:/[\w.-]+){1,2}(?:/[^/]+)*/?$"
)

def safe_github_url(value: str | None) -> str | None:
    """Validate and sanitize a GitHub URL.

    Only allows https://github.com/... URLs with valid paths.
    Rejects HTTP, non-GitHub domains, credentials, fragments, non-standard ports, and malformed URLs.

    Args:
        value: URL string to validate

    Returns:
        The original URL if valid, None otherwise
    """
    if not value or not isinstance(value, str):
        return None
    value = value.strip()
    if not value:
        return None
    if not GITHUB_URL_PATTERN.match(value):
        return None
    try:
        parsed = urlparse(value)
        if parsed.scheme != "https":
            return None
        # Check netloc without port
        netloc = parsed.netloc.split(":")[0].lower()
        if netloc not in ("github.com", "www.github.com"):
            return None
        # Only allow standard port 443 or no port
        if parsed.port and parsed.port != 443:
            return None
        if parsed.username or parsed.password:
            return None
        if parsed.fragment:
            return None
        return value
    except Exception:
        return None

# =============================================================================
# PILL KINDS MAPPING (Spec 7.2)
# =============================================================================

PILL_KINDS = {
    "critical": "--rr-critical",
    "high": "--rr-high",
    "medium": "--rr-medium",
    "low": "--rr-low",
    "info": "--rr-info",
    "success": "--rr-success",
    "warning": "--rr-warning",
    "verified": "--rr-verified",
    "unverified": "--rr-unverified",
    "pending": "--rr-pending",
    "default": "--rr-border",
    "slate": "--rr-text-tertiary",
    "green": "--rr-success",
    "amber": "--rr-warning",
}


# =============================================================================
# CSS INJECTION
# =============================================================================

def inject_product_styles() -> None:
    """Inject all CSS variables and global styles for the ReviewRadar design system."""
    st.markdown(
        """
<style>
/* =============================================================================
   CSS VARIABLES (Spec Section 5 - 52 variables)
   ============================================================================= */
:root {
  color-scheme: dark;
  /* Base */
  --rr-bg: #0D1117;
  --rr-panel: #161B22;
  --rr-panel-hover: #1F2428;
  --rr-border: #30363D;
  --rr-border-strong: #484F58;

  /* Text */
  --rr-text: #E6EDF3;
  --rr-text-secondary: #8B949E;
  --rr-text-tertiary: #6E7681;

  /* Accent (restrained — only for primary actions, links, focus) */
  --rr-accent: #58A6FF;
  --rr-accent-hover: #79C0FF;
  --rr-accent-muted: rgba(88, 166, 255, 0.15);

  /* Semantic colors (severity, status) */
  --rr-critical: #F85149;
  --rr-high: #F0883E;
  --rr-medium: #D29922;
  --rr-low: #A371F7;
  --rr-info: #58A6FF;
  --rr-success: #3FB950;
  --rr-warning: #D29922;

  /* Semantic muted (for backgrounds/borders with opacity) */
  --rr-success-muted: rgba(63, 185, 80, 0.15);
  --rr-warning-muted: rgba(210, 153, 34, 0.15);

  /* Semantic icon background opacity variants */
  --rr-success-icon-bg: rgba(63, 185, 80, 0.2);
  --rr-warning-icon-bg: rgba(210, 153, 34, 0.2);

  /* Verification pills */
  --rr-verified: #3FB950;
  --rr-unverified: #F0883E;
  --rr-pending: #D29922;

  /* Spacing scale (8px base) */
  --rr-space-1: 4px;
  --rr-space-2: 8px;
  --rr-space-3: 12px;
  --rr-space-4: 16px;
  --rr-space-5: 24px;
  --rr-space-6: 32px;
  --rr-space-7: 48px;
  --rr-space-8: 64px;

  /* Typography */
  --rr-font-sans: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
  --rr-font-mono: "JetBrains Mono", "Fira Code", "SF Mono", Menlo, Consolas, monospace;
  --rr-text-xs: 0.75rem;
  --rr-text-sm: 0.875rem;
  --rr-text-base: 1rem;
  --rr-text-lg: 1.125rem;
  --rr-text-xl: 1.25rem;
  --rr-text-2xl: 1.5rem;
  --rr-text-3xl: 1.875rem;
  --rr-text-4xl: 2.25rem;

  /* Radius */
  --rr-radius-sm: 4px;
  --rr-radius-md: 6px;
  --rr-radius-lg: 8px;
  --rr-radius-xl: 12px;

  /* Shadows */
  --rr-shadow-sm: 0 1px 2px rgba(0,0,0,0.3);
  --rr-shadow-md: 0 4px 12px rgba(0,0,0,0.4);
  --rr-shadow-lg: 0 8px 24px rgba(0,0,0,0.5);

  /* Transitions */
  --rr-transition-fast: 120ms ease;
  --rr-transition-base: 200ms ease;
}

/* =============================================================================
   GLOBAL STYLES
   ============================================================================= */

/* Page background and base typography */
.stApp {
  background: var(--rr-bg);
  color: var(--rr-text);
  font-family: var(--rr-font-sans);
}

/* Hide Streamlit header */
[data-testid="stHeader"] {
  background: transparent;
}

/* Sidebar styling */
[data-testid="stSidebar"] {
  background: var(--rr-panel);
  border-right: 1px solid var(--rr-border);
  min-width: 260px;
  max-width: 260px;
}

[data-testid="stSidebarContent"] {
  padding-top: var(--rr-space-5);
  padding-left: var(--rr-space-4);
  padding-right: var(--rr-space-4);
  padding-bottom: var(--rr-space-5);
}

/* Main content container */
.block-container {
  max-width: 1400px;
  padding-top: var(--rr-space-5);
  padding-bottom: var(--rr-space-8);
  padding-left: var(--rr-space-6);
  padding-right: var(--rr-space-6);
}

/* Typography */
h1, h2, h3, h4, h5, h6 {
  color: var(--rr-text);
  letter-spacing: -0.02em;
  line-height: 1.2;
}

h1 { font-size: var(--rr-text-3xl); font-weight: 600; }
h2 { font-size: var(--rr-text-2xl); font-weight: 600; }
h3 { font-size: var(--rr-text-xl); font-weight: 600; }
h4 { font-size: var(--rr-text-lg); font-weight: 500; }

p, span, div, label {
  color: var(--rr-text);
}

/* Links */
a {
  color: var(--rr-accent);
  text-decoration: none;
  transition: color var(--rr-transition-fast);
}

a:hover {
  color: var(--rr-accent-hover);
}

/* Selection */
::selection {
  background: var(--rr-accent-muted);
  color: var(--rr-text);
}

/* Scrollbar */
::-webkit-scrollbar {
  width: 8px;
  height: 8px;
}

::-webkit-scrollbar-track {
  background: var(--rr-bg);
}

::-webkit-scrollbar-thumb {
  background: var(--rr-border);
  border-radius: 4px;
}

::-webkit-scrollbar-thumb:hover {
  background: var(--rr-border-strong);
}

/* Focus visible */
*:focus-visible {
  outline: 2px solid var(--rr-accent);
  outline-offset: 2px;
}

/* =============================================================================
   COMPONENT STYLES
   ============================================================================= */

/* Sidebar Logo */
.rr-logo {
  display: flex;
  align-items: center;
  gap: var(--rr-space-2);
  margin-bottom: var(--rr-space-6);
  padding-bottom: var(--rr-space-4);
  border-bottom: 1px solid var(--rr-border);
}

.rr-logo-icon {
  width: 32px;
  height: 32px;
  background: linear-gradient(135deg, var(--rr-accent), var(--rr-low));
  border-radius: var(--rr-radius-md);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 16px;
}

.rr-logo-text {
  font-size: var(--rr-text-xl);
  font-weight: 700;
  color: var(--rr-text);
  letter-spacing: -0.02em;
}

/* Sidebar Navigation */
.rr-nav {
  display: flex;
  flex-direction: column;
  gap: var(--rr-space-1);
  margin-bottom: var(--rr-space-6);
}

.rr-nav-item {
  display: flex;
  align-items: center;
  gap: var(--rr-space-3);
  padding: var(--rr-space-2) var(--rr-space-3);
  border-radius: var(--rr-radius-md);
  color: var(--rr-text-secondary);
  font-size: var(--rr-text-sm);
  font-weight: 500;
  cursor: pointer;
  transition: background-color var(--rr-transition-fast), color var(--rr-transition-fast), border-color var(--rr-transition-fast);
  border: none;
  background: transparent;
  width: 100%;
  text-align: left;
}

.rr-nav-item:hover {
  background: var(--rr-panel-hover);
  color: var(--rr-text);
}

.rr-nav-item.active {
  background: var(--rr-accent-muted);
  color: var(--rr-accent);
  border-left: 3px solid var(--rr-accent);
}

.rr-nav-icon {
  width: 20px;
  height: 20px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

/* Sidebar Divider */
.rr-sidebar-divider {
  height: 1px;
  background: var(--rr-border);
  margin: var(--rr-space-4) 0;
}

/* Mode Selector */
.rr-mode-selector {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: var(--rr-space-3);
  background: var(--rr-panel-hover);
  border: 1px solid var(--rr-border);
  border-radius: var(--rr-radius-md);
  margin-bottom: var(--rr-space-3);
}

.rr-mode-info {
  display: flex;
  align-items: center;
  gap: var(--rr-space-2);
}

.rr-mode-label {
  font-size: var(--rr-text-xs);
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: var(--rr-text-tertiary);
}

.rr-mode-value {
  font-size: var(--rr-text-sm);
  font-weight: 600;
  color: var(--rr-text);
}

.rr-status-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
}

.rr-status-dot.demo {
  background: var(--rr-warning);
  box-shadow: 0 0 8px var(--rr-warning);
}

.rr-status-dot.live {
  background: var(--rr-success);
  box-shadow: 0 0 8px var(--rr-success);
}

/* Settings Link */
.rr-settings-link {
  display: flex;
  align-items: center;
  gap: var(--rr-space-2);
  padding: var(--rr-space-2) var(--rr-space-3);
  color: var(--rr-text-secondary);
  font-size: var(--rr-text-sm);
  font-weight: 500;
  border-radius: var(--rr-radius-md);
  transition: background-color var(--rr-transition-fast), color var(--rr-transition-fast), border-color var(--rr-transition-fast);
  text-decoration: none;
}

.rr-settings-link:hover {
  background: var(--rr-panel-hover);
  color: var(--rr-text);
}

/* Page Header */
.rr-page-header {
  margin-bottom: var(--rr-space-6);
}

.rr-page-header-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--rr-space-4);
  margin-bottom: var(--rr-space-2);
}

.rr-page-title {
  font-size: var(--rr-text-3xl);
  font-weight: 600;
  color: var(--rr-text);
  letter-spacing: -0.02em;
  margin: 0;
  line-height: 1.2;
}

.rr-page-description {
  font-size: var(--rr-text-base);
  color: var(--rr-text-secondary);
  margin: var(--rr-space-2) 0 0 0;
  line-height: 1.5;
}

.rr-page-context {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--rr-space-3);
  margin-top: var(--rr-space-3);
  padding-top: var(--rr-space-3);
  border-top: 1px solid var(--rr-border);
}

.rr-context-item {
  display: flex;
  align-items: center;
  gap: var(--rr-space-2);
  font-size: var(--rr-text-sm);
  color: var(--rr-text-tertiary);
  font-family: var(--rr-font-mono);
}

.rr-context-separator {
  color: var(--rr-border);
}

/* Mode Pill in Header */
.rr-mode-pill {
  display: inline-flex;
  align-items: center;
  gap: var(--rr-space-1);
  padding: var(--rr-space-1) var(--rr-space-3);
  border-radius: var(--rr-radius-xl);
  font-size: var(--rr-text-xs);
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  white-space: nowrap;
}

.rr-mode-pill.demo {
  background: var(--rr-warning-muted);
  color: var(--rr-warning);
  border: 1px solid var(--rr-warning-muted);
}

.rr-mode-pill.live {
  background: var(--rr-success-muted);
  color: var(--rr-success);
  border: 1px solid var(--rr-success-muted);
}

/* Metric Card */
.rr-metric-card {
  background: var(--rr-panel);
  border: 1px solid var(--rr-border);
  border-radius: var(--rr-radius-lg);
  padding: var(--rr-space-5);
  transition: background-color var(--rr-transition-base), border-color var(--rr-transition-base);
}

.rr-metric-card:hover {
  border-color: var(--rr-border-strong);
  background: var(--rr-panel-hover);
}

.rr-metric-icon {
  width: 40px;
  height: 40px;
  border-radius: var(--rr-radius-md);
  background: var(--rr-accent-muted);
  display: flex;
  align-items: center;
  justify-content: center;
  margin-bottom: var(--rr-space-3);
  color: var(--rr-accent);
  font-size: 20px;
}

.rr-metric-label {
  font-size: var(--rr-text-xs);
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: var(--rr-text-tertiary);
  margin-bottom: var(--rr-space-1);
}

.rr-metric-value {
  font-size: var(--rr-text-3xl);
  font-weight: 700;
  color: var(--rr-text);
  line-height: 1;
  margin-bottom: var(--rr-space-2);
}

.rr-metric-trend {
  display: inline-flex;
  align-items: center;
  gap: var(--rr-space-1);
  font-size: var(--rr-text-xs);
  font-weight: 500;
}

.rr-metric-trend.positive {
  color: var(--rr-success);
}

.rr-metric-trend.negative {
  color: var(--rr-critical);
}

.rr-metric-trend.neutral {
  color: var(--rr-text-tertiary);
}

/* Pill / Badge */
.rr-pill {
  display: inline-flex;
  align-items: center;
  padding: var(--rr-space-1) var(--rr-space-2);
  border-radius: var(--rr-radius-xl);
  font-size: var(--rr-text-xs);
  font-weight: 600;
  line-height: 1;
  white-space: nowrap;
}

.rr-pill::before {
  content: "";
  width: 6px;
  height: 6px;
  border-radius: 50%;
  margin-right: var(--rr-space-1);
  background: currentColor;
}

/* Finding Row */
.rr-finding-row {
  display: grid;
  grid-template-columns: 80px 1fr 120px 1fr;
  gap: var(--rr-space-4);
  align-items: center;
  padding: var(--rr-space-3) var(--rr-space-4);
  background: var(--rr-panel);
  border: 1px solid var(--rr-border);
  border-radius: var(--rr-radius-md);
  transition: background-color var(--rr-transition-fast), border-color var(--rr-transition-fast);
  cursor: pointer;
}

.rr-finding-row:hover {
  background: var(--rr-panel-hover);
  border-color: var(--rr-border-strong);
}

.rr-finding-row.expanded {
  border-color: var(--rr-accent);
  background: var(--rr-accent-muted);
}

.rr-finding-severity {
  display: flex;
  align-items: center;
  justify-content: center;
}

.rr-finding-title {
  font-size: var(--rr-text-sm);
  font-weight: 500;
  color: var(--rr-text);
}

.rr-finding-category {
  font-size: var(--rr-text-xs);
  color: var(--rr-text-tertiary);
  font-family: var(--rr-font-mono);
}

.rr-finding-file {
  font-size: var(--rr-text-xs);
  color: var(--rr-text-secondary);
  font-family: var(--rr-font-mono);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* Finding Detail */
.rr-finding-detail {
  background: var(--rr-panel);
  border: 1px solid var(--rr-border);
  border-radius: var(--rr-radius-lg);
  padding: var(--rr-space-5);
  margin-top: var(--rr-space-3);
  animation: rr-slide-down 200ms ease;
}

@keyframes rr-slide-down {
  from {
    opacity: 0;
    transform: translateY(-8px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.rr-finding-detail-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--rr-space-4);
  margin-bottom: var(--rr-space-4);
  padding-bottom: var(--rr-space-4);
  border-bottom: 1px solid var(--rr-border);
}

.rr-finding-detail-title {
  font-size: var(--rr-text-lg);
  font-weight: 600;
  color: var(--rr-text);
  margin: 0;
}

.rr-finding-detail-badges {
  display: flex;
  flex-wrap: wrap;
  gap: var(--rr-space-2);
}

.rr-finding-detail-section {
  margin-bottom: var(--rr-space-5);
}

.rr-finding-detail-section:last-child {
  margin-bottom: 0;
}

.rr-finding-detail-section-title {
  font-size: var(--rr-text-xs);
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: var(--rr-text-tertiary);
  margin-bottom: var(--rr-space-2);
}

.rr-finding-detail-content {
  font-size: var(--rr-text-sm);
  color: var(--rr-text-secondary);
  line-height: 1.6;
}

.rr-finding-detail-code {
  background: var(--rr-bg);
  border: 1px solid var(--rr-border);
  border-radius: var(--rr-radius-md);
  padding: var(--rr-space-3);
  font-family: var(--rr-font-mono);
  font-size: var(--rr-text-xs);
  color: var(--rr-text);
  overflow-x: auto;
  white-space: pre-wrap;
  word-break: break-word;
}

.rr-finding-meta {
  display: flex;
  flex-wrap: wrap;
  gap: var(--rr-space-3);
  padding-top: var(--rr-space-4);
  border-top: 1px solid var(--rr-border);
}

.rr-finding-meta-item {
  display: flex;
  align-items: center;
  gap: var(--rr-space-1);
  font-size: var(--rr-text-xs);
  color: var(--rr-text-tertiary);
}

/* Empty State */
.rr-empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: var(--rr-space-8) var(--rr-space-6);
  text-align: center;
  background: var(--rr-panel);
  border: 1px solid var(--rr-border);
  border-radius: var(--rr-radius-xl);
}

.rr-empty-state-icon {
  width: 64px;
  height: 64px;
  border-radius: var(--rr-radius-xl);
  background: var(--rr-accent-muted);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 28px;
  color: var(--rr-accent);
  margin-bottom: var(--rr-space-4);
}

.rr-empty-state-title {
  font-size: var(--rr-text-xl);
  font-weight: 600;
  color: var(--rr-text);
  margin-bottom: var(--rr-space-2);
}

.rr-empty-state-message {
  font-size: var(--rr-text-base);
  color: var(--rr-text-secondary);
  max-width: 400px;
  margin-bottom: var(--rr-space-5);
  line-height: 1.5;
}

.rr-empty-state-action {
  display: inline-flex;
  align-items: center;
  gap: var(--rr-space-2);
  padding: var(--rr-space-2) var(--rr-space-4);
  background: var(--rr-accent);
  color: var(--rr-bg);
  font-size: var(--rr-text-sm);
  font-weight: 600;
  border-radius: var(--rr-radius-md);
  border: none;
  cursor: pointer;
  transition: background-color var(--rr-transition-fast), color var(--rr-transition-fast), border-color var(--rr-transition-fast);
}

.rr-empty-state-action:hover {
  background: var(--rr-accent-hover);
}

@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }
}

/* Section Rule */
.rr-section-rule {
  height: 1px;
  background: var(--rr-border);
  margin: var(--rr-space-6) 0;
  border: none;
}

/* Mode Notices */
.rr-notice {
  display: flex;
  align-items: flex-start;
  gap: var(--rr-space-3);
  padding: var(--rr-space-4);
  border-radius: var(--rr-radius-lg);
  margin-bottom: var(--rr-space-5);
}

.rr-notice-icon {
  width: 24px;
  height: 24px;
  border-radius: var(--rr-radius-md);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  font-size: 12px;
}

.rr-notice.demo {
  background: var(--rr-warning-muted);
  border: 1px solid var(--rr-warning-muted);
}

.rr-notice.demo .rr-notice-icon {
  background: var(--rr-warning-icon-bg);
  color: var(--rr-warning);
}

.rr-notice.live {
  background: var(--rr-success-muted);
  border: 1px solid var(--rr-success-muted);
}

.rr-notice.live .rr-notice-icon {
  background: var(--rr-success-icon-bg);
  color: var(--rr-success);
}

.rr-notice-content {
  flex: 1;
}

.rr-notice-title {
  font-size: var(--rr-text-sm);
  font-weight: 600;
  margin-bottom: var(--rr-space-1);
}

.rr-notice.demo .rr-notice-title {
  color: var(--rr-warning);
}

.rr-notice.live .rr-notice-title {
  color: var(--rr-success);
}

.rr-notice-message {
  font-size: var(--rr-text-sm);
  color: var(--rr-text-secondary);
  line-height: 1.5;
}

/* Button Overrides for Streamlit */
div[data-testid="stButton"] > button {
  background: var(--rr-panel-hover) !important;
  color: var(--rr-text) !important;
  border: 1px solid var(--rr-border) !important;
  border-radius: var(--rr-radius-md) !important;
  font-family: var(--rr-font-sans) !important;
  font-size: var(--rr-text-sm) !important;
  font-weight: 500 !important;
  padding: var(--rr-space-2) var(--rr-space-4) !important;
  transition: background-color var(--rr-transition-fast), color var(--rr-transition-fast), border-color var(--rr-transition-fast) !important;
}

div[data-testid="stButton"] > button:hover {
  background: var(--rr-accent-muted) !important;
  border-color: var(--rr-accent) !important;
  color: var(--rr-accent) !important;
}

div[data-testid="stButton"] > button[kind="primary"] {
  background: var(--rr-accent) !important;
  color: var(--rr-bg) !important;
  border-color: var(--rr-accent) !important;
}

div[data-testid="stButton"] > button[kind="primary"]:hover {
  background: var(--rr-accent-hover) !important;
  border-color: var(--rr-accent-hover) !important;
}

/* Selectbox */
div[data-testid="stSelectbox"] > div {
  background: var(--rr-panel) !important;
  border-color: var(--rr-border) !important;
}

/* Text Input */
div[data-testid="stTextInput"] > div > div > input {
  background: var(--rr-panel) !important;
  border-color: var(--rr-border) !important;
  color: var(--rr-text) !important;
}

/* Expander */
details[data-testid="stExpander"] {
  background: var(--rr-panel) !important;
  border: 1px solid var(--rr-border) !important;
  border-radius: var(--rr-radius-md) !important;
}

details[data-testid="stExpander"] summary {
  color: var(--rr-text) !important;
  font-weight: 500 !important;
}

/* Dataframe */
[data-testid="stDataFrame"] {
  background: var(--rr-panel) !important;
  border: 1px solid var(--rr-border) !important;
  border-radius: var(--rr-radius-md) !important;
}

/* Metric */
[data-testid="stMetric"] {
  background: var(--rr-panel) !important;
  border: 1px solid var(--rr-border) !important;
  border-radius: var(--rr-radius-lg) !important;
  padding: var(--rr-space-4) !important;
}

[data-testid="stMetricLabel"] {
  color: var(--rr-text-tertiary) !important;
  font-size: var(--rr-text-xs) !important;
  font-weight: 600 !important;
  text-transform: uppercase !important;
  letter-spacing: 0.05em !important;
}

[data-testid="stMetricValue"] {
  color: var(--rr-text) !important;
  font-size: var(--rr-text-2xl) !important;
  font-weight: 700 !important;
}

/* Tabs */
[data-testid="stTabs"] button {
  color: var(--rr-text-secondary) !important;
  font-weight: 500 !important;
}

[data-testid="stTabs"] button[aria-selected="true"] {
  color: var(--rr-accent) !important;
  border-bottom: 2px solid var(--rr-accent) !important;
}

/* Responsive */
@media (max-width: 1024px) {
  .block-container {
    padding-left: var(--rr-space-4);
    padding-right: var(--rr-space-4);
  }

  .rr-finding-row {
    grid-template-columns: 70px 1fr;
    grid-template-rows: auto auto;
  }

  .rr-finding-category {
    grid-column: 1;
    grid-row: 2;
  }

  .rr-finding-file {
    grid-column: 2;
    grid-row: 2;
  }
}

@media (max-width: 768px) {
  [data-testid="stSidebar"] {
    min-width: 100%;
    max-width: 100%;
  }

  .rr-page-title {
    font-size: var(--rr-text-2xl);
  }

  .rr-metric-value {
    font-size: var(--rr-text-2xl);
  }
}
</style>
""",
        unsafe_allow_html=True,
    )


# =============================================================================
# COMPONENT FUNCTIONS
# =============================================================================

def render_sidebar(
    nav_items: list[str],
    current_page: str,
    data_mode: str,
    on_nav_change: Callable[[str], None],
    on_mode_change: Callable[[str], None],
) -> None:
    """Render the full sidebar with logo, navigation, mode toggle, and settings link.

    Args:
        nav_items: List of navigation item labels
        current_page: Currently active page label
        data_mode: Current data mode ("DEMO" or "LIVE")
        on_nav_change: Callback when navigation item clicked
        on_mode_change: Callback when mode changed
    """
    with st.sidebar:
        # Logo
        st.markdown(
            """
            <div class="rr-logo">
                <div class="rr-logo-icon">◈</div>
                <div class="rr-logo-text">ReviewRadar</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Navigation
        st.markdown('<div class="rr-nav">', unsafe_allow_html=True)
        for item in nav_items:
            is_active = item == current_page
            active_class = "active" if is_active else ""

            # Icon mapping
            icons = {
                "Overview": "📊",
                "Analyze Changes": "🔍",
                "Model Performance": "📈",
                "Demo Lab": "🧪",
                "About": "ℹ️",
                "Settings": "⚙️",
            }
            icon = icons.get(item, "•")

            if st.button(
                f"{icon}  {item}",
                key=f"nav_{item}",
                use_container_width=True,
                type="secondary" if not is_active else "primary",
            ):
                on_nav_change(item)
        st.markdown('</div>', unsafe_allow_html=True)

        # Divider
        st.markdown('<div class="rr-sidebar-divider"></div>', unsafe_allow_html=True)

        # Mode Selector
        mode_label = "DEMO MODE" if data_mode == "DEMO" else "LIVE MODE"
        dot_class = "demo" if data_mode == "DEMO" else "live"

        st.markdown(
            f"""
            <div class="rr-mode-selector">
                <div class="rr-mode-info">
                    <span class="rr-mode-label">Data Source</span>
                    <span class="rr-mode-value">{mode_label}</span>
                </div>
                <div class="rr-status-dot {dot_class}"></div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Mode dropdown
        mode_options = ["DEMO", "LIVE"]
        mode_index = mode_options.index(data_mode)

        selected_mode = st.selectbox(
            "Mode",
            mode_options,
            index=mode_index,
            key="mode_selector",
            label_visibility="collapsed",
        )

        if selected_mode != data_mode:
            on_mode_change(selected_mode)

        if st.button("⚙️  Settings", key="sidebar_settings_link", use_container_width=True):
            on_nav_change("Settings")


def render_page_header(
    title: str,
    description: str,
    context: dict | None = None,
    mode_pill: str = "DEMO MODE",
) -> None:
    """Render the top page header with title, description, context breadcrumb, and mode pill.

    Args:
        title: Page title
        description: Page description
        context: Optional dict with keys like 'repo', 'pr', 'branch'
        mode_pill: Mode pill text ("DEMO MODE" or "LIVE MODE")
    """
    mode_class = "demo" if "DEMO" in mode_pill.upper() else "live"

    context_html = ""
    if context:
        items = []
        if context.get("repo"):
            items.append(f'<span class="rr-context-item">{escape(str(context["repo"]))}</span>')
        if context.get("pr"):
            items.append(f'<span class="rr-context-separator">·</span><span class="rr-context-item">PR #{escape(str(context["pr"]))}</span>')
        if context.get("branch"):
            items.append(f'<span class="rr-context-separator">·</span><span class="rr-context-item">{escape(str(context["branch"]))}</span>')
        if items:
            context_html = f'<div class="rr-page-context">{"".join(items)}</div>'

    st.markdown(
        f"""
        <div class="rr-page-header">
            <div class="rr-page-header-row">
                <div>
                    <h1 class="rr-page-title">{escape(title)}</h1>
                    <p class="rr-page-description">{escape(description)}</p>
                </div>
                <span class="rr-mode-pill {mode_class}">{escape(mode_pill)}</span>
            </div>
            {context_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def metric_card(
    label: str,
    value: str,
    icon: str | None = None,
    trend: str | None = None,
) -> None:
    """Render a KPI metric card.

    Args:
        label: Metric label
        value: Metric value
        icon: Optional emoji/icon string
        trend: Optional trend string (e.g., "+12%", "-5%")
    """
    trend_html = ""
    if trend:
        trend_class = "neutral"
        if trend.startswith("+") or trend.startswith("↑"):
            trend_class = "positive"
        elif trend.startswith("-") or trend.startswith("↓"):
            trend_class = "negative"
        trend_html = f'<span class="rr-metric-trend {trend_class}">{escape(trend)}</span>'

    icon_html = ""
    if icon:
        icon_html = f'<div class="rr-metric-icon">{icon}</div>'

    st.markdown(
        f"""
        <div class="rr-metric-card">
            {icon_html}
            <div class="rr-metric-label">{escape(label)}</div>
            <div class="rr-metric-value">{escape(value)}</div>
            {trend_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def pill(text: str, kind: str = "default") -> str:
    """Return HTML for a status/severity/verification badge pill.

    Args:
        text: Pill text
        kind: Pill kind from PILL_KINDS

    Returns:
        HTML string for the pill
    """
    color_var = PILL_KINDS.get(kind, PILL_KINDS["default"])
    return f'<span class="rr-pill" style="color: var({color_var}); border: 1px solid var({color_var});">{escape(str(text))}</span>'


def finding_row(finding: Any, on_click: Callable[[], None]) -> None:
    """Render a table row for a finding in the findings list.

    Args:
        finding: Finding object with attributes: severity, title, category, file_path
        on_click: Callback when row is clicked
    """
    severity = getattr(finding, "severity", "info")
    title = getattr(finding, "title", "Unknown")
    category = getattr(finding, "category", "general")
    file_path = getattr(finding, "file_path", getattr(finding, "path", ""))

    # Severity pill
    severity_map = {
        "critical": "critical",
        "high": "high",
        "medium": "medium",
        "low": "low",
        "info": "info",
        "informational": "info",
    }
    severity_kind = severity_map.get(severity.lower(), "default")
    severity_pill = pill(severity.capitalize(), severity_kind)

    # Truncate file path
    display_path = file_path
    if len(display_path) > 40:
        display_path = "..." + display_path[-37:]

    row_html = f"""
    <div class="rr-finding-row">
        <div class="rr-finding-severity">{severity_pill}</div>
        <div class="rr-finding-title">{escape(title)}</div>
        <div class="rr-finding-category">{escape(category)}</div>
        <div class="rr-finding-file">{escape(display_path)}</div>
    </div>
    """
    st.markdown(row_html, unsafe_allow_html=True)

    # Use a button for click handling (Streamlit-compatible)
    if st.button("", key=f"finding_row_{id(finding)}", use_container_width=True):
        on_click()


def finding_detail(finding: Any) -> None:
    """Render an expanded finding detail panel.

    Args:
        finding: Finding object with attributes for detail view
    """
    severity = getattr(finding, "severity", "info")
    title = getattr(finding, "title", "Unknown")
    category = getattr(finding, "category", "general")
    file_path = getattr(finding, "file_path", getattr(finding, "path", ""))
    line_number = getattr(finding, "line_number", getattr(finding, "lines", None))
    evidence = getattr(finding, "evidence", "")
    explanation = getattr(finding, "explanation", "")
    impact = getattr(finding, "impact", "")
    fix = getattr(finding, "fix", getattr(finding, "suggested_fix", ""))
    test = getattr(finding, "test", getattr(finding, "suggested_test", ""))
    source = getattr(finding, "source", "Static Analysis")
    verification_raw = getattr(finding, "verified", getattr(finding, "verification", "Unverified"))
    if isinstance(verification_raw, bool):
        is_verified = verification_raw
        ver_text = "Verified" if is_verified else "Unverified"
    else:
        ver_text = str(verification_raw)
        is_verified = ver_text.lower() in ("verified", "true")
    confidence = getattr(finding, "confidence", None)

    severity_map = {
        "critical": "critical",
        "high": "high",
        "medium": "medium",
        "low": "low",
        "info": "info",
        "informational": "info",
    }
    severity_kind = severity_map.get(severity.lower(), "default")
    severity_pill = pill(severity.capitalize(), severity_kind)
    verified_kind = "verified" if is_verified else ("pending" if "partially" in ver_text.lower() else "unverified")
    verified_pill = pill(ver_text, verified_kind)
    confidence_pill = pill(f"Confidence: {confidence}", "info") if confidence else ""
    source_pill = pill(source, "slate")

    st.markdown(
        f"""
        <div class="rr-finding-detail">
            <div class="rr-finding-detail-header">
                <div>
                    {severity_pill}
                    <h2 class="rr-finding-detail-title" style="margin-top: var(--rr-space-2);">{escape(title)}</h2>
                </div>
                <div class="rr-finding-detail-badges">
                    {verified_pill}
                    {confidence_pill}
                    {source_pill}
                </div>
            </div>

            <div class="rr-finding-detail-section">
                <div class="rr-finding-detail-section-title">Location</div>
                <div class="rr-finding-detail-content" style="font-family: var(--rr-font-mono);">
                    {escape(file_path)}{f" ({escape(str(line_number))})" if line_number else ""}
                </div>
            </div>

            <div class="rr-finding-detail-section">
                <div class="rr-finding-detail-section-title">Evidence</div>
                <div class="rr-finding-detail-code">{escape(evidence)}</div>
            </div>

            <div class="rr-finding-detail-section">
                <div class="rr-finding-detail-section-title">What Happened</div>
                <div class="rr-finding-detail-content">{escape(explanation)}</div>
            </div>

            <div class="rr-finding-detail-section">
                <div class="rr-finding-detail-section-title">Impact</div>
                <div class="rr-finding-detail-content">{escape(impact)}</div>
            </div>

            <div class="rr-finding-detail-section">
                <div class="rr-finding-detail-section-title">Recommended Fix</div>
                <div class="rr-finding-detail-content">{escape(fix)}</div>
            </div>

            <div class="rr-finding-detail-section">
                <div class="rr-finding-detail-section-title">Test Case</div>
                <div class="rr-finding-detail-content">{escape(test)}</div>
            </div>

            <div class="rr-finding-meta">
                <span class="rr-finding-meta-item">{source_pill}</span>
                <span class="rr-finding-meta-item">{verified_pill}</span>
                {f'<span class="rr-finding-meta-item">{confidence_pill}</span>' if confidence else ''}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def empty_state(
    title: str,
    message: str,
    action: dict | None = None,
) -> None:
    """Render an empty state illustration.

    Args:
        title: Empty state title
        message: Empty state message
        action: Optional dict with 'label' and 'callback' for action button
    """
    st.markdown(
        f"""
        <div class="rr-empty-state">
            <div class="rr-empty-state-icon">📭</div>
            <h3 class="rr-empty-state-title">{escape(title)}</h3>
            <p class="rr-empty-state-message">{escape(message)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Handle action button click
    if action and action.get("callback"):
        if st.button(action.get("label", "Continue"), key=f"empty_action_{id(action)}", type="primary"):
            action["callback"]()


def section_rule() -> None:
    """Render a horizontal section divider."""
    st.markdown('<hr class="rr-section-rule">', unsafe_allow_html=True)


def demo_notice() -> None:
    """Render the DEMO mode notice banner."""
    st.markdown(
        """
        <div class="rr-notice demo">
            <div class="rr-notice-icon">⚠</div>
            <div class="rr-notice-content">
                <div class="rr-notice-title">DEMO MODE</div>
                <div class="rr-notice-message">This deterministic example uses local fixtures, not GitHub or external LLMs. No credentials or network access are required.</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def live_notice() -> None:
    """Render the LIVE mode notice banner."""
    st.markdown(
        """
        <div class="rr-notice live">
            <div class="rr-notice-icon">✓</div>
            <div class="rr-notice-content">
                <div class="rr-notice-title">GITHUB LIVE MODE</div>
                <div class="rr-notice-message">Repository and pull-request data was retrieved read-only. Start a review to run the local analyzers and configured AI reviewers.</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
