# Dashboard Layout Specification
## DataCraft AI Studio

## 1. Global application shell
- Canvas: `#F6F8F6`
- Sidebar: 264px expanded, 78px collapsed on desktop; off-canvas on mobile
- Top bar: 64–72px high
- Main content: responsive grid, 22–48px desktop gutters, 15px mobile gutter
- Cards: white, 10–14px radius, thin sage-gray border, restrained shadow
- Primary action: dark forest green
- Typography: Inter; page titles 28–32px, section headings 20–24px, body 14–16px

The frontend exposes focused views in the URL using `dataset` and `view` query
parameters. Sidebar navigation separates Overview, Data preview, Data quality,
Explore, AI insights, AI Analyst, Analysis history, Report history, and Cleaning
history while retaining each visited analysis view's local state. Dataset and
view links can be bookmarked, shared within the workspace, and restored with
browser back/forward navigation.

## 2. Overview page
### Header
- Greeting: “Good morning”
- Subtitle: “Turn your data into decisions.”
- Primary CTA: `Upload dataset`
- Secondary CTA: `Explore sample`

### First-time state
Large upload dropzone centered in the content area:
- CSV and Excel support label
- Drag/drop and browse actions
- Sample retail dataset option
- File-size limit shown from backend configuration

### Active dataset state
- KPI summary for records, fields, missing values, and duplicates
- Quick actions to inspect records, review data quality, or explore charts
- Compact calculated business findings with a link to the full insights view
- CSV, PDF, and original-file download actions

Do not show meaningless KPI metrics before a dataset or activity exists.

## 3. Data preview page
Top bar:
- Dataset name and version
- File type and upload time
- Actions: replace file, export, dataset menu

Summary strip:
- Row count
- Column count
- Missing cells
- Exact duplicate rows

Main body:
- Left/upper: schema and column-role list
- Center: searchable, sortable preview table
- Side panel: inferred schema and per-field missingness. Table supports search,
client-side sorting on the loaded page, and server pagination.
Selecting an inferred field opens a keyboard-accessible detail panel with its
computed type/role, missingness, distinct count, numeric summary (when
available), most-common value, and sample values.

## 4. Data Quality page
Top row:
- Overall quality score with documented formula
- Completeness
- Duplicate rows
- Type/validation issues

Below:
- Quality breakdown chart
- Issue table: severity, column, count, explanation, recommended action
- Filters: all, missing, duplicates, types, categories, possible outliers

Clicking an issue opens a detail drawer with examples and the detection rule.

## 5. Cleaning History page
Layout:
- Header with dataset version and `Restore original`
- Left panel: issues and recommendations
- Center: before/after sample preview
- Right panel: operation details, strategy, impact, approval

Action bar:
- Number of selected changes
- Expected row/value impact
- `Reject selected`
- `Apply approved changes`

After execution, show a compact summary and retain version/audit history. All
proposals require an impact preview before approval; changes are not applied
until the user explicitly applies approved changes.

## 6. Analytics dashboard
### Header
Dataset selector, date filter (if applicable), global filters, export menu.

### KPI row
- Total records
- Selected measure total (e.g., revenue, when detected)
- Average order value (only when valid columns exist)
- Data-quality score

KPI cards must adapt to schema; never assume every dataset contains sales columns.

### Main grid
- 8-column chart: time trend or recommended primary chart
- 4-column card: key findings
- 6-column chart: category comparison
- 6-column chart: distribution/correlation or regional comparison
- Full-width: data-quality and anomaly review table

Use a responsive 12-column grid on desktop and one column on mobile.

## 7. AI Analyst page
Three zones:
1. Context rail: active dataset, column list, filters, suggested questions.
2. Conversation canvas: question, answer, chart/table, follow-ups.
3. Optional inspector: execution method, SQL/tool call, timing, warnings.

Composer:
- Multiline input
- Send button
- Mode selector (`Auto`, `Tool-based`, `SQL`)
- Keyboard shortcut hint
- Dataset context badge

Each result:
- Summary
- Chart/table
- Evidence and calculation metadata
- `View SQL` or `View tool details`
- Copy/export actions
- Suggested follow-up chips

The dedicated Analysis history view reuses saved dataset-scoped Analyst results.
It supports text search, mode filtering, and reopening an answer with its
evidence and execution details.

The Report history view lists successfully downloaded PDF reports for the
active dataset, including their version and download time. History is local to
the current browser; a listed report can be regenerated from its stored dataset
version while that dataset version remains available.

## 8. Insights & Reports page
- Insight cards with severity/type, evidence metric, date range, and recommended next step
- Report builder with sections to include
- Preview and `Generate PDF`
- Download history

## 9. History page
Table columns:
- Dataset
- Session title
- Date
- Execution mode
- Status
- Duration
- Open/export actions

## 10. Empty and error states
- No dataset: upload or sample CTA
- No quality issues: positive state with checks performed
- No chart possible: explain missing required data types
- SQL blocked: show safe reason and offer tool-based mode
- Model unavailable: keep deterministic profiling usable and show retry guidance

## 11. Implemented navigation and state
The sidebar is grouped into Workspace, Analyze, and Manage. Desktop users can
collapse it to an icon rail; mobile users open it as a dismissible drawer. The
sidebar scrolls independently when its navigation or footer exceeds the viewport.
Analyst suggestions are generated from the active dataset's inferred numeric
and categorical/date fields. Visited Explore, Insights, Analyst, Analysis
history, and Cleaning views stay mounted while hidden so local chart,
conversation, and review state survives view changes.
