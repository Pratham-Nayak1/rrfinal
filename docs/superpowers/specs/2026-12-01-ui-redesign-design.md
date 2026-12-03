# ReviewRadar 2.0 UI Redesign — Design Specification

> **Status:** Draft for review  
> **Target branch:** `ui-redesign` (based on commit `87adfdf`)

---

## 1. Intent & Why

ReviewRadar is an AI-powered code review workspace. The current product UI (`product_app.py`) is functional but visually utilitarian — default Streamlit look, inconsistent spacing, minimal typography hierarchy, and a color scheme that doesn't convey a professional developer tool.

The goal is a **cohesive dark developer-tool aesthetic** (Linear, Vercel, GitHub) that makes the product feel polished and trustworthy while preserving every bit of existing backend logic and demo data.

---

## 2. Goals, Non-Goals, Anti-Goals

| Goals | Non-Goals | Anti-Goals |
|-------|-----------|------------|
| Refined dark theme (deep charcoal `#0D1117`, panels `#161B22`, borders `#30363D`) | Rewrite to React/Next.js — must stay native Streamlit | Hard-coded colors without CSS variables |
| Consistent 8px spacing system, Inter/UI font stack | Change any backend logic, mock data, or review engine | Breaking DEMO mode or LIVE mode toggle |
| Professional sidebar with compact logo, 5 nav items, mode toggle | Add new pages or features | Over-engineering CSS (no animation libraries) |
| Top header with page title, context, DEMO/LIVE pill | Modify data models (Repository, PR, Finding, Review) | Shipping without verifying PR #184 (3 findings) and PR #11 (clean) |
| Overview: welcome, summary metrics, recent review card | | |
| Review Detail (Analyze Changes): master-detail, finding table, expandable detail | | |
| Model Performance: clean charts, metric cards | | |
| Demo Lab: example exploration | | |
| About: honest project description | | |

---

## 3. Constraints

- **Tech:** Python 3.11+, Streamlit 1.38+, CSS via `st.markdown(unsafe_allow_html=True)`
- **Theming:** CSS custom properties (variables) only — no inline styles in component functions
- **Components:** Use native Streamlit (`st.columns`, `st.expander`, `st.container`, `st.dataframe`, `st.metric`) + scoped CSS classes
- **Branch:** Work on `ui-redesign`; preserve `main` at `87adfdf`
- **Demo verification:** PR #184 → 3 findings across categories; PR #11 → clean "No actionable findings"

---

## 4. Approaches Considered

| Approach | Trade-offs | Decision |
|----------|------------|----------|
| **Scoped CSS variables + Streamlit native** (chosen) | Minimal JS, works with Streamlit's rerun model, easy to maintain | ✅ Matches constraints exactly |
| Full custom HTML/CSS in `st.html` | More control, but fragile across reruns, breaks Streamlit widgets | ❌ Too risky |
| Migrate to React/Next.js + Streamlit backend | Best UX, but complete rewrite, out of scope | ❌ Non-goal |
| Tailwind via CDN | Fast iteration, but large bundle, class soup in markdown | ❌ Overkill for scoped needs |

---

## 5. Design System (CSS Variables)

```css
:root {
  /* Base */
  --rr-bg: #0D1117;           /* Deep charcoal page background */
  --rr-panel: #161B22;        /* Card/panel background */
  --rr-panel-hover: #1F2428;  /* Hover state for interactive panels */
  --rr-border: #30363D;       /* Borders, dividers */
  --rr-border-strong: #484F58;/* Stronger borders */
  
  /* Text */
  --rr-text: #E6EDF3;         /* Primary text */
  --rr-text-secondary: #8B949E; /* Secondary/muted text */
  --rr-text-tertiary: #6E7681;  /* Tertiary/placeholder text */
  
  /* Accent (restrained — only for primary actions, links, focus) */
  --rr-accent: #58A6FF;       /* Primary blue */
  --rr-accent-hover: #79C0FF; /* Hover */
  --rr-accent-muted: rgba(88, 166, 255, 0.15); /* Backgrounds */
  
  /* Semantic colors (severity, status) */
  --rr-critical: #F85149;
  --rr-high: #F0883E;
  --rr-medium: #D29922;
  --rr-low: #A371F7;
  --rr-info: #58A6FF;
  --rr-success: #3FB950;
  --rr-warning: #D29922;
  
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
  --rr-text-xs: 0.75rem;    /* 12px */
  --rr-text-sm: 0.875rem;   /* 14px */
  --rr-text-base: 1rem;     /* 16px */
  --rr-text-lg: 1.125rem;   /* 18px */
  --rr-text-xl: 1.25rem;    /* 20px */
  --rr-text-2xl: 1.5rem;    /* 24px */
  --rr-text-3xl: 1.875rem;  /* 30px */
  --rr-text-4xl: 2.25rem;   /* 36px */
  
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
```

---

## 6. Page Specifications

### 6.1 Sidebar (Global)
```
┌─────────────────────────────────┐
│  ◈  ReviewRadar                 │  ← Compact logo + wordmark
│  ─────────────────────────────  │
│  📊 Overview                    │  ← Nav item (active highlighted)
│  🔍 Analyze Changes             │
│  📈 Model Performance           │
│  🧪 Demo Lab                    │
│  ℹ️ About                       │
│  ─────────────────────────────  │
│  [DEMO MODE ▼]  ●               │  ← Mode selector + status dot
│  Settings (gear icon)           │
└─────────────────────────────────┘
```
- Width: 260px collapsed, no expansion needed
- Active nav: accent left border (3px) + accent text
- Mode toggle: dropdown with DEMO/LIVE, shows colored status dot
- Settings: link button to Settings page

### 6.2 Top Header (Per Page)
```
┌────────────────────────────────────────────────────────────┐
│  Page Title                                    [DEMO MODE] │
│  Page description / context                                │
│  Repo: owner/repo  ·  PR: #184  ·  Branch: feature/xyz     │  ← Context breadcrumb (when applicable)
└────────────────────────────────────────────────────────────┘
```
- Page title: `--rr-text-3xl`, weight 600
- Description: `--rr-text-secondary`, `--rr-text-base`
- Context row: `--rr-text-tertiary`, `--rr-text-sm`, monospace for repo/PR/branch
- DEMO/LIVE pill: top right, consistent styling

### 6.3 Overview Page (New — replaces "Repositories" as landing)
```
┌────────────────────────────────────────────────────────────┐
│  Welcome back                                              │
│  Your AI code review workspace                            │
├─────────────┬─────────────┬─────────────┬────────────────┤
│  24         │  184        │  98%        │  3.2m          │
│  Reviews    │  PRs Analyzed│  Clean Rate │  Avg Time      │
│  this week  │  this month │             │  per review    │
├─────────────┴─────────────┴─────────────┴────────────────┤
│  Recent Review Activity                                    │
│  ┌──────────────────────────────────────────────────────┐ │
│  │ #184  Add user authentication      3 findings        │ │
│  │ reviewradar/api  ·  2h ago  ·  Critical: 1  High: 1 │ │
│  └──────────────────────────────────────────────────────┘ │
│  ┌──────────────────────────────────────────────────────┐ │
│  │ #11   Fix typo in README             Clean           │ │
│  │ reviewradar/docs  ·  5h ago  ·  No findings          │ │
│  └──────────────────────────────────────────────────────┘ │
│  [View all reviews →]                                      │
└────────────────────────────────────────────────────────────┘
```
- Hero: welcoming, not empty
- 4 metric cards with icons
- Recent review cards: clickable → navigate to Review Detail
- "View all" links to Analyze Changes (PR list filtered to reviewed)

### 6.4 Analyze Changes Page (formerly "Pull Requests" + "Review Detail")
**This is the most critical page — master/detail layout**

#### 6.4.1 PR List (Left / Top on mobile)
```
┌────────────────────────────────────────────────────────────┐
│  Filters: [Repository ▼]  [Search PRs...]  [Status ▼]     │
├────────────────────────────────────────────────────────────┤
│  ▸ #184  Add user authentication          [Critical: 1]   │
│    reviewradar/api  ·  feature/auth → main  ·  2h ago     │
│  ▸ #11    Fix typo in README              [Clean]         │
│    reviewradar/docs  ·  fix/typo → main  ·  5h ago        │
│  ▸ #203  Refactor payment flow            [High: 2]       │
│    reviewradar/core  ·  refactor/pay → main  ·  1d ago    │
└────────────────────────────────────────────────────────────┘
```
- Clickable rows → loads detail on right (or below on mobile)
- Severity summary pill per row
- Status filter: All / Analyzed / Clean / Failed / Pending

#### 6.4.2 Review Detail (Right / Bottom on mobile)
```
┌────────────────────────────────────────────────────────────┐
│  #184  Add user authentication          [Analyzed]  [DEMO] │
│  reviewradar/api  ·  octocat  ·  feature/auth → main      │
│  Head commit abc1234  ·  Analyzed 2h ago                  │
├────────────────────────────────────────────────────────────┤
│  Finding Summary          │  Findings (table)             │
│  ┌─┬─┬─┬─┬─┐              │  ┌────┬──────────┬────┬────┐  │
│  │1│1│0│0│0│  ← counts   │  │Sev │ Title    │ Cat│File│  │
│  │C│H│M│L│I│              │  │Crit│ SQL inj  │Secu│auth│  │
│  └─┴─┴─┴─┴─┘              │  │High│ Hardcode │Arch│cfg │  │
│                          │  │Med │  ...     │... │... │  │
│  Total: 2                │  └────┴──────────┴────┴────┘  │
│                          │  Click row → expands below    │
├────────────────────────────────────────────────────────────┤
│  ▼ Finding: Potential SQL Injection (Critical)            │
│  ┌──────────────────────────────────────────────────────┐ │
│  │ Evidence: Line 42: cursor.execute(f"SELECT * FROM... │ │
│  │                                                      │ │
│  │ What: User input directly interpolated into SQL     │ │
│  │ Impact: Full database compromise possible           │ │
│  │ Fix: Use parameterized queries                      │ │
│  │ Test: Add test with ' OR '1'='1 payload             │ │
│  │                                                      │ │
│  │ Source: Bandit  ·  Verified: ✓  ·  Confidence: 95%  │ │
│  └──────────────────────────────────────────────────────┘ │
└────────────────────────────────────────────────────────────┘
```
- Finding summary: 5 metric cards (Critical/High/Medium/Low/Info)
- Findings table: sortable, click to expand
- Expanded detail: evidence (code block), explanation, impact, fix, test in 2-column layout
- Source/Verification/Confidence badges
- Diff/Source tabs at bottom (existing functionality)

### 6.5 Model Performance Page
```
┌────────────────────────────────────────────────────────────┐
│  Model Performance                              [DEMO MODE]│
│  Evaluation metrics across reviewer models                 │
├─────────────┬─────────────┬─────────────┬────────────────┤
│  0.92       │  0.87       │  0.94       │  0.89          │
│  Precision  │  Recall     │  F1 Score   │  Accuracy      │
├─────────────┴─────────────┴─────────────┴────────────────┤
│  ┌─────────────────────────┐  ┌─────────────────────────┐ │
│  │ Precision-Recall Curve  │  │ Confusion Matrix        │ │
│  │ (interactive chart)     │  │ (heatmap)               │ │
│  └─────────────────────────┘  └─────────────────────────┘ │
├────────────────────────────────────────────────────────────┤
│  Per-Category Metrics                                      │
│  ┌────────────────┬────────┬────────┬────────┬────────┐   │
│  │ Category       │ Prec.  │ Recall │ F1     │ Count │   │
│  │ Bug & Security │ 0.94   │ 0.89   │ 0.91   │ 156   │   │
│  │ Architecture   │ 0.88   │ 0.85   │ 0.86   │ 203   │   │
│  │ Static Analysis│ 0.96   │ 0.92   │ 0.94   │ 412   │   │
│  └────────────────┴────────┴────────┴────────┴────────┘   │
└────────────────────────────────────────────────────────────┘
```
- 4 metric cards at top
- Two charts side by side (use `st.plotly_chart` or `st.altair_chart`)
- Per-category table with sortable columns
- Clean, readable chart styling matching theme

### 6.6 Demo Lab Page
```
┌────────────────────────────────────────────────────────────┐
│  Demo Lab                                    [DEMO MODE]   │
│  Explore example reviews with different finding patterns   │
├────────────────────────────────────────────────────────────┤
│  Example 1: Security-Heavy PR          [3 findings]       │
│  reviewradar/api #184  ·  Critical: 1, High: 1, Med: 1    │
│  ────────────────────────────────────────────────────────  │
│  SQL Injection (Critical)  ·  Hardcoded Secret (High)     │
│  Insecure Defaults (Medium)                                    │
│  [Open Review →]                                           │
│                                                             │
│  Example 2: Architecture-Focused PR      [2 findings]     │
│  reviewradar/core #203  ·  High: 1, Medium: 1             │
│  ────────────────────────────────────────────────────────  │
│  God Class (High)  ·  Circular Dependency (Medium)        │
│  [Open Review →]                                           │
│                                                             │
│  Example 3: Clean PR                     [0 findings]     │
│  reviewradar/docs #11  ·  Clean                            │
│  ────────────────────────────────────────────────────────  │
│  No actionable findings detected                          │
│  [Open Review →]                                           │
└────────────────────────────────────────────────────────────┘
```
- Card per example PR
- Summary badges, clickable to open Review Detail
- Pre-selects the PR in Analyze Changes

### 6.7 About Page
```
┌────────────────────────────────────────────────────────────┐
│  About ReviewRadar                               [DEMO]    │
│                                                             │
│  ReviewRadar is an AI-assisted code review platform that    │
│  combines static analysis (Ruff, Bandit) with LLM-based     │
│  reasoning to catch bugs, security issues, and architectural│
│  problems in pull requests.                                 │
│                                                             │
│  ────────────────────────────────────────────────────────  │
│  What this demo shows                                       │
│  • Deterministic mock reviews — no live GitHub or LLM calls │
│  • Three example PRs: security-heavy, architecture-focused, │
│    and clean                                                │
│  • All findings are illustrative; verification badges are   │
│    simulated and have not been independently confirmed      │
│                                                             │
│  ────────────────────────────────────────────────────────  │
│  Architecture                                               │
│  • reviewradar_ui   — Streamlit product UI (this app)      │
│  • reviewradar_ai   — Review orchestration, adjudication    │
│  • reviewradar_analysis — Static analysis wrappers         │
│  • reviewradar_github — GitHub App integration (read-only)  │
│  • reviewradar_evaluation — Benchmarking & calibration     │
│                                                             │
│  ────────────────────────────────────────────────────────  │
│  Links                                                      │
│  [GitHub Repository]  [Documentation]  [Report an Issue]   │
└────────────────────────────────────────────────────────────┘
```
- Honest, transparent about demo nature
- Architecture overview
- External links

---

## 7. Component Specifications (reviewradar_ui/components.py)

### 7.1 Required Components
| Component | Purpose | Signature |
|-----------|---------|-----------|
| `inject_product_styles()` | Injects all CSS variables + global styles | `() -> None` |
| `render_sidebar(nav_items, current_page, data_mode, on_nav_change, on_mode_change)` | Full sidebar with logo, nav, mode toggle | `(list[str], str, str, callable, callable) -> None` |
| `render_page_header(title, description, context=None, mode_pill="DEMO MODE")` | Top header with title, desc, context row | `(str, str, dict|None, str) -> None` |
| `metric_card(label, value, icon=None, trend=None)` | KPI card for dashboards | `(str, str, str|None, str|None) -> None` |
| `pill(text, kind="default")` | Status/severity/verification badges | `(str, str) -> str` (returns HTML) |
| `finding_row(finding, on_click)` | Table row for findings list | `(Finding, callable) -> None` |
| `finding_detail(finding)` | Expanded finding detail panel | `(Finding) -> None` |
| `empty_state(title, message, action=None)` | Empty state illustration | `(str, str, dict|None) -> None` |
| `section_rule()` | Horizontal divider | `() -> None` |
| `demo_notice()` / `live_notice()` | Mode indicators | `() -> None` |

### 7.2 Pill Kinds
```python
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
```

---

## 8. Data Flow (Unchanged)

```
product_app.py (main)
  ├── initialize_state() — session_state defaults
  ├── inject_product_styles() — CSS injection
  ├── render_sidebar() — navigation + mode
  ├── render_page_header() — per-page header
  ├── Data loading:
  │   ├── DEMO: get_repositories(), get_pull_requests(), get_reviews()
  │   └── LIVE: GitHubService → repositories_from_github(), pull_requests_from_github()
  └── Page routing:
      ├── "Overview" → NEW: render_overview_page()
      ├── "Analyze Changes" → render_pull_requests_page() + render_review_page()
      ├── "Model Performance" → NEW: render_model_performance_page()
      ├── "Demo Lab" → NEW: render_demo_lab_page()
      ├── "About" → NEW: render_about_page()
      └── "Settings" → render_settings_page()
```

---

## 9. File Modifications

| File | Change Type | Description |
|------|-------------|-------------|
| `reviewradar_ui/components.py` | **Major rewrite** | New design system, all components |
| `product_app.py` | **Major rewrite** | New sidebar, header, page routing, Overview page |
| `reviewradar_ui/pull_requests.py` | **Modify** | Update to new table/list style, integrate with detail view |
| `reviewradar_ui/reviews.py` | **Major rewrite** | Master/detail layout, finding table, expanded detail |
| `reviewradar_ui/history.py` | **Remove/Replace** | Merge into Overview + Analyze Changes |
| `reviewradar_ui/repositories.py` | **Remove** | Merge into Overview |
| `reviewradar_ui/settings.py` | **Modify** | Visual polish only |
| `reviewradar_ui/live_reviews.py` | **Modify** | Visual polish only |
| `reviewradar_ui/__init__.py` | **Add** | Export new page renderers |
| **New:** `reviewradar_ui/overview.py` | **Create** | Overview page |
| **New:** `reviewradar_ui/model_performance.py` | **Create** | Model Performance page |
| **New:** `reviewradar_ui/demo_lab.py` | **Create** | Demo Lab page |
| **New:** `reviewradar_ui/about.py` | **Create** | About page |

---

## 10. Verification Checklist (Definition of Done)

- [ ] `git checkout -b ui-redesign` from `87adfdf`
- [ ] Streamlit runs on `localhost:8501` without errors
- [ ] **Sidebar:** Logo, 5 nav items, mode toggle with status dot, Settings link
- [ ] **Header:** Title, description, context breadcrumb, DEMO/LIVE pill on every page
- [ ] **Overview:** Hero, 4 metric cards, 2 recent review cards (clickable → Analyze Changes)
- [ ] **Analyze Changes:** PR list with filters, severity pills; clicking PR loads detail on right
- [ ] **Review Detail:** Finding summary (5 metric cards), findings table (sortable), expandable detail with evidence/fix/test, source/verification/confidence badges
- [ ] **Model Performance:** 4 metric cards, 2 charts, per-category table
- [ ] **Demo Lab:** 3 example cards matching mock data (PR #184, #203, #11), clickable
- [ ] **About:** Honest description, architecture, links
- [ ] **DEMO mode verification:**
  - [ ] PR #184 (reviewradar/api) → 3 findings (1 Critical, 1 High, 1 Medium across categories)
  - [ ] PR #11 (reviewradar/docs) → "No actionable findings" clean state
- [ ] **LIVE mode toggle:** Shows notice, doesn't crash when GitHub not configured
- [ ] **Responsive:** Works at 1440px, 1024px, 768px (sidebar collapses gracefully)
- [ ] **No console errors**, no layout shift on navigation
- [ ] Commit: `feat(ui): complete redesign with dark developer-tool aesthetic`

---

## 11. Implementation Sequence

1. **components.py** — Design system foundation (CSS variables, all components)
2. **product_app.py** — Sidebar, header, routing, Overview page
3. **overview.py** — Overview page implementation
4. **pull_requests.py** — PR list with new styling
5. **reviews.py** — Review detail master/detail (most complex)
6. **model_performance.py** — Charts and metrics
7. **demo_lab.py** — Example cards
8. **about.py** — Content page
9. **settings.py, live_reviews.py** — Visual polish
10. **Verification** — Run through all pages, test PR #184 and #11

---

## 12. Review Focus (Risk Areas)

| Risk | Mitigation |
|------|------------|
| CSS variable bleeding into Streamlit internals | Scoped selectors (`.rr-` prefix), test in browser devtools |
| `st.columns` / `st.container` layout breaking on rerun | Use stable keys, test navigation loops |
| Finding detail expansion state lost on rerun | Store expanded finding ID in session_state |
| Chart libraries (Plotly/Altair) not respecting theme | Explicit theme config in chart construction |
| DEMO/LIVE mode state inconsistency | Single source of truth in session_state, tested transitions |
| Sidebar navigation state lost | Persist `product_page` in session_state, test all routes |

---

*End of Design Specification*