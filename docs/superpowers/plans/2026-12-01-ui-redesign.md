# ReviewRadar 2.0 UI Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete visual redesign of the ReviewRadar 2.0 Streamlit product UI with a refined dark developer-tool aesthetic (Linear/Vercel/GitHub style) while preserving all existing backend logic, mock data, and DEMO/LIVE mode functionality.

**Architecture:** Streamlit 1.38+ with CSS custom properties (variables) injected via `st.markdown(unsafe_allow_html=True)`. Component-based architecture in `reviewradar_ui/` package. Single-page app routing via `st.session_state.product_page`. DEMO/LIVE mode toggle in sidebar controls data source.

**Tech Stack:** Python 3.11+, Streamlit 1.38+, CSS custom properties, Plotly/Altair for charts, native Streamlit widgets (`st.columns`, `st.expander`, `st.container`, `st.dataframe`, `st.metric`)

**Spec:** `docs/superpowers/specs/2026-12-01-ui-redesign-design.md`

## Global Constraints

- CSS variables only — no inline styles in component functions
- Scoped selectors with `.rr-` prefix to avoid Streamlit internals bleed
- Preserve all existing data models (Repository, PullRequest, Finding, Review dataclasses)
- DEMO/LIVE mode toggle must remain fully functional
- Work on `ui-redesign` branch; preserve `main` at commit `87adfdf`
- Demo verification: PR #184 → 3 findings (Critical: 1, High: 1, Medium: 1); PR #11 → clean state
- Responsive at 1440px, 1024px, 768px
- No animation libraries, no external CSS frameworks

## Review Focus

| Input Class / Failure Mode | Expected Behavior | Test Location |
|----------------------------|-------------------|---------------|
| CSS variable bleeding into Streamlit internals | All custom styles scoped to `.rr-*` selectors; no global pollution | Manual verification in browser devtools |
| `st.columns` / `st.container` layout breaking on rerun | Stable keys used; navigation loops tested | Task 2, Task 5 verification steps |
| Finding detail expansion state lost on rerun | Expanded finding ID stored in `session_state` | Task 5 step 4 |
| Chart libraries (Plotly/Altair) not respecting theme | Explicit theme config in chart construction | Task 6 step 3 |
| DEMO/LIVE mode state inconsistency | Single source of truth in `session_state.data_mode`; tested transitions | Task 2 step 4 |

---

### Task 1: Create Design System Foundation (components.py)

**Files:**
- Modify: `reviewradar_ui/components.py` (complete rewrite)
- Test: Manual visual verification at `localhost:8501`

**Interfaces:**
- Consumes: None (foundation task)
- Produces: All CSS variables, component functions listed in spec section 7.1

- [ ] **Step 1: Write the failing test**

```python
# No automated test - visual verification only
# Run: streamlit run product_app.py
# Expected: App loads without CSS errors, dark theme visible
```

- [ ] **Step 2: Run test to verify it fails**

Run: `streamlit run product_app.py --server.headless=true`
Expected: Current components.py loads but with old styling (not new design system)

- [ ] **Step 3: Implement complete design system in `reviewradar_ui/components.py`**

Replace entire file with new design system including:
- All CSS variables from spec section 5 (52 variables)
- Global styles: body background, typography, scrollbar, selection
- `inject_product_styles()` — injects all CSS
- `render_sidebar(nav_items, current_page, data_mode, on_nav_change, on_mode_change)` — full sidebar per spec 6.1
- `render_page_header(title, description, context=None, mode_pill="DEMO MODE")` — top header per spec 6.2
- `metric_card(label, value, icon=None, trend=None)` — KPI card
- `pill(text, kind="default")` — returns HTML for status/severity/verification badges
- `finding_row(finding, on_click)` — table row for findings list
- `finding_detail(finding)` — expanded finding detail panel
- `empty_state(title, message, action=None)` — empty state illustration
- `section_rule()` — horizontal divider
- `demo_notice()` / `live_notice()` — mode indicators
- Pill kinds mapping from spec 7.2

- [ ] **Step 4: Run test to verify it passes**

Run: `streamlit run product_app.py`
Expected: App loads with new dark theme, sidebar renders with 5 nav items, mode toggle works

- [ ] **Step 5: Commit**

```bash
git add reviewradar_ui/components.py
git commit -m "feat(ui): design system with CSS variables and core components"
```

---

### Task 2: Rewrite product_app.py with New Sidebar, Header, Routing, and Overview Page

**Files:**
- Modify: `product_app.py` (major rewrite)
- Create: `reviewradar_ui/overview.py` (new page)
- Modify: `reviewradar_ui/__init__.py` (export new renderers)
- Test: Manual verification at `localhost:8501`

**Interfaces:**
- Consumes: `components.inject_product_styles`, `components.render_sidebar`, `components.render_page_header`, `components.demo_notice`, `components.live_notice`, `overview.render_overview_page`, `pull_requests.render_pull_requests_page`, `reviews.render_review_page`, `model_performance.render_model_performance_page`, `demo_lab.render_demo_lab_page`, `about.render_about_page`, `settings.render_settings_page`, `live_reviews.render_live_review_page`
- Produces: Main app entry point with new routing

- [ ] **Step 1: Create `reviewradar_ui/overview.py` with `render_overview_page(repositories, pull_requests, reviews)`**

Per spec 6.3: Hero welcome, 4 metric cards (Reviews this week, PRs analyzed this month, Clean rate, Avg time per review), 2 recent review cards clickable → navigate to Analyze Changes with PR pre-selected

- [ ] **Step 2: Create `reviewradar_ui/model_performance.py` with `render_model_performance_page()`**

Per spec 6.5: 4 metric cards (Precision, Recall, F1, Accuracy), 2 charts side-by-side (PR curve, Confusion matrix), per-category sortable table. Use mock data for demo.

- [ ] **Step 3: Create `reviewradar_ui/demo_lab.py` with `render_demo_lab_page(repositories, pull_requests, reviews)`**

Per spec 6.6: 3 example cards (PR #184 security-heavy, PR #203 architecture-focused, PR #11 clean), each with summary badges and "Open Review" button that navigates to Analyze Changes with PR pre-selected.

- [ ] **Step 4: Create `reviewradar_ui/about.py` with `render_about_page()`**

Per spec 6.7: Honest description, what demo shows, architecture overview, external links.

- [ ] **Step 5: Update `reviewradar_ui/__init__.py` to export new page renderers**

Add: `from .overview import render_overview_page`, `from .model_performance import render_model_performance_page`, `from .demo_lab import render_demo_lab_page`, `from .about import render_about_page`

- [ ] **Step 6: Rewrite `product_app.py` completely**

New structure per spec section 8:
- `initialize_state()` — session_state defaults including `product_page="Overview"`
- `inject_product_styles()` — from components
- Sidebar: `render_sidebar()` with nav_items=["Overview", "Analyze Changes", "Model Performance", "Demo Lab", "About"], mode toggle, Settings link
- Header: `render_page_header()` on every page
- Data loading: DEMO (mock) vs LIVE (GitHub) — unchanged logic
- Page routing:
  - "Overview" → `render_overview_page(repositories, pull_requests, reviews)`
  - "Analyze Changes" → `render_pull_requests_page(repositories, pull_requests)` + detail view
  - "Model Performance" → `render_model_performance_page()`
  - "Demo Lab" → `render_demo_lab_page(repositories, pull_requests, reviews)`
  - "About" → `render_about_page()`
  - "Settings" → `render_settings_page(config, service, connection)`
  - "Review Detail" (LIVE mode) → `render_live_review_page(detail, service)`
- DEMO/LIVE notice: `demo_notice()` or `live_notice()` from components

- [ ] **Step 7: Run test to verify it passes**

Run: `streamlit run product_app.py`
Expected: All 5 nav items work, Overview page loads with hero + metrics + recent reviews, mode toggle switches DEMO/LIVE, Settings accessible

- [ ] **Step 8: Commit**

```bash
git add product_app.py reviewradar_ui/overview.py reviewradar_ui/model_performance.py reviewradar_ui/demo_lab.py reviewradar_ui/about.py reviewradar_ui/__init__.py
git commit -m "feat(ui): new app shell with sidebar, header, routing, and 4 new pages"
```

---

### Task 3: Update pull_requests.py — PR List with New Styling

**Files:**
- Modify: `reviewradar_ui/pull_requests.py` (significant update)
- Test: Manual verification at `localhost:8501`

**Interfaces:**
- Consumes: `components.pill`, `components.section_rule`, `components.render_page_header`
- Produces: `render_pull_requests_page(repositories, pull_requests)` with new table/list style

- [ ] **Step 1: Update `render_pull_requests_page(repositories, pull_requests)`**

Per spec 6.4.1:
- Filters row: Repository dropdown, Search input, Status dropdown (All/Analyzed/Clean/Failed/Pending)
- PR list: Clickable rows with severity summary pill per row
- Row format: `#184  Add user authentication  [Critical: 1]` / `reviewradar/api  ·  feature/auth → main  ·  2h ago`
- Clicking row → sets `st.session_state.selected_pr` and `st.session_state.product_page = "Analyze Changes"` (detail view handled in reviews.py)
- Use `st.container` for each row with hover styling via CSS

- [ ] **Step 2: Run test to verify it passes**

Run: `streamlit run product_app.py`
Navigate to "Analyze Changes" → PR list renders with filters, severity pills, clickable rows

- [ ] **Step 3: Commit**

```bash
git add reviewradar_ui/pull_requests.py
git commit -m "feat(ui): analyze changes PR list with new styling and filters"
```

---

### Task 4: Rewrite reviews.py — Review Detail Master/Detail (Most Complex)

**Files:**
- Modify: `reviewradar_ui/reviews.py` (major rewrite)
- Test: Manual verification at `localhost:8501` with PR #184 and PR #11

**Interfaces:**
- Consumes: `components.pill`, `components.finding_row`, `components.finding_detail`, `components.section_rule`, `components.render_page_header`, `mock_data.Finding`, `mock_data.Review`, `mock_data.review_for`
- Produces: `render_review_page(repositories, pull_requests, reviews)` with master/detail layout

- [ ] **Step 1: Implement finding summary metric cards (5 cards: Critical, High, Medium, Low, Info)**

Per spec 6.4.2: 5 metric cards using `st.columns(5)` with counts from `_finding_counts()`

- [ ] **Step 2: Implement findings table (sortable, click to expand)**

- Use `st.dataframe` or custom table with `st.columns` for: Severity (pill), Title, Category, File
- Click handling: Store expanded finding ID in `st.session_state.expanded_finding`
- Sortable: Use `st.dataframe` with column config or implement custom sort via session_state

- [ ] **Step 3: Implement expanded finding detail panel**

Per spec 6.4.2: Evidence (code block), Explanation, Impact (left column), Fix, Test (right column), Source/Verification/Confidence badges
- Use `components.finding_detail(finding)` component
- Show/hide based on `st.session_state.expanded_finding`

- [ ] **Step 4: Implement Diff/Source tabs at bottom (preserve existing functionality)**

- `st.tabs(["Diff", "Source Files"])` with existing expander logic

- [ ] **Step 5: Handle empty states (clean PR, failed, not analyzed)**

Per spec: Clean → success message; Failed → error; Not analyzed → info

- [ ] **Step 6: Run test to verify it passes**

Run: `streamlit run product_app.py`
Navigate to Analyze Changes → Click PR #184 → Verify 3 findings (Critical: 1, High: 1, Medium: 1) across categories
Click PR #11 → Verify "No actionable findings" clean state
Test finding expansion, tabs, navigation back

- [ ] **Step 7: Commit**

```bash
git add reviewradar_ui/reviews.py
git commit -m "feat(ui): review detail master/detail with finding table and expandable details"
```

---

### Task 5: Implement Model Performance Page with Charts

**Files:**
- Modify: `reviewradar_ui/model_performance.py` (created in Task 2, now implement charts)
- Test: Manual verification at `localhost:8501`

**Interfaces:**
- Consumes: `components.metric_card`, `components.render_page_header`, `components.section_rule`, Plotly/Altair
- Produces: `render_model_performance_page()` with charts

- [ ] **Step 1: Add mock metric data and per-category data**

Create mock data matching spec: Precision 0.92, Recall 0.87, F1 0.94, Accuracy 0.89; 3 categories with metrics

- [ ] **Step 2: Implement Precision-Recall curve chart (Plotly)**

- Use `st.plotly_chart` with dark theme config: `template="plotly_dark"`, custom colors matching `--rr-accent`
- X: Recall, Y: Precision, line chart

- [ ] **Step 3: Implement Confusion Matrix heatmap (Plotly)**

- Use `px.imshow` or `go.Heatmap` with dark theme
- Categories: True Positive, False Positive, False Negative, True Negative

- [ ] **Step 4: Implement per-category sortable table**

- `st.dataframe` with column config for sorting
- Columns: Category, Precision, Recall, F1, Count

- [ ] **Step 5: Run test to verify it passes**

Run: `streamlit run product_app.py`
Navigate to "Model Performance" → Verify 4 metric cards, 2 charts render with dark theme, table sortable

- [ ] **Step 6: Commit**

```bash
git add reviewradar_ui/model_performance.py
git commit -m "feat(ui): model performance page with charts and metrics table"
```

---

### Task 6: Polish Settings and Live Reviews Pages

**Files:**
- Modify: `reviewradar_ui/settings.py` (visual polish)
- Modify: `reviewradar_ui/live_reviews.py` (visual polish)
- Test: Manual verification at `localhost:8501`

**Interfaces:**
- Consumes: `components.render_page_header`, `components.pill`, `components.section_rule`, `components.panel` (if added)
- Produces: Visually consistent pages

- [ ] **Step 1: Update `settings.py` with new header, panels, consistent spacing**

- Replace `st.markdown` panels with CSS-styled containers using `.rr-panel` class
- Use `render_page_header("Settings & GitHub installation", "Connect a GitHub App installation...")`
- Consistent pill styling for connection status
- 8px spacing system throughout

- [ ] **Step 2: Update `live_reviews.py` with new header, consistent styling**

- `render_page_header` with PR title, context breadcrumb
- Consistent metric cards for Files changed, Additions, Deletions, Diff status
- Finding expanders use new pill styles
- Code blocks respect theme

- [ ] **Step 3: Run test to verify it passes**

Run: `streamlit run product_app.py`
Navigate to Settings → Verify visual consistency
Test LIVE mode (if GitHub configured) or verify DEMO mode notice

- [ ] **Step 4: Commit**

```bash
git add reviewradar_ui/settings.py reviewradar_ui/live_reviews.py
git commit -m "feat(ui): visual polish for settings and live review pages"
```

---

### Task 7: Remove Obsolete Files and Final Verification

**Files:**
- Delete: `reviewradar_ui/history.py`
- Delete: `reviewradar_ui/repositories.py`
- Modify: `reviewradar_ui/__init__.py` (remove old exports)
- Test: Full regression at `localhost:8501`

**Interfaces:**
- Consumes: None
- Produces: Clean package without dead code

- [ ] **Step 1: Remove `history.py` and `repositories.py`**

These are replaced by Overview + Analyze Changes per spec

- [ ] **Step 2: Update `__init__.py` to remove old exports**

Remove: `from .history import render_history_page`, `from .repositories import render_repositories_page`

- [ ] **Step 3: Full verification checklist (spec section 10)**

Run: `streamlit run product_app.py`
- [ ] Sidebar: Logo, 5 nav items, mode toggle with status dot, Settings link
- [ ] Header: Title, description, context breadcrumb, DEMO/LIVE pill on every page
- [ ] Overview: Hero, 4 metric cards, 2 recent review cards (clickable → Analyze Changes)
- [ ] Analyze Changes: PR list with filters, severity pills; clicking PR loads detail
- [ ] Review Detail: Finding summary (5 metric cards), findings table (sortable), expandable detail with evidence/fix/test, source/verification/confidence badges
- [ ] Model Performance: 4 metric cards, 2 charts, per-category table
- [ ] Demo Lab: 3 example cards matching mock data (PR #184, #203, #11), clickable
- [ ] About: Honest description, architecture, links
- [ ] DEMO mode: PR #184 → 3 findings (1 Critical, 1 High, 1 Medium); PR #11 → clean state
- [ ] LIVE mode toggle: Shows notice, doesn't crash when GitHub not configured
- [ ] Responsive: Works at 1440px, 1024px, 768px
- [ ] No console errors, no layout shift on navigation

- [ ] **Step 4: Commit**

```bash
git rm reviewradar_ui/history.py reviewradar_ui/repositories.py
git add reviewradar_ui/__init__.py
git commit -m "feat(ui): complete redesign with dark developer-tool aesthetic"
```

---

## Execution Handoff

**Plan complete and saved to `docs/superpowers/plans/2026-12-01-ui-redesign.md`. Please review the plan. Which execution approach would you prefer?**

- **Subagent-driven** - A fresh subagent implements each task and a fresh reviewer checks it before the next one starts, then a whole-branch review at the end. Most thorough; costs a fresh context per task and per review.
- **Native** - I implement every task myself in this session, the way this harness runs work, then one fresh reviewer on the most capable model checks the whole branch. Cheapest and fastest; no independent review until the end. Runs well with a mid-tier session model, since the plan carries the design.

**For this plan I recommend Native, because the tasks are highly sequential (each depends on the previous task's components), there are 7 focused tasks, and visual verification is required at each step which works best in a single session. Does the plan capture what you want, and which approach should we use?**