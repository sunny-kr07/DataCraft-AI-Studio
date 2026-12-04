# Application Flow
## DataCraft AI Studio — AI Data Analysis Copilot

## 1. Main user flow
1. User opens Overview.
2. User uploads CSV/XLSX or chooses a sample dataset.
3. Backend validates file, creates dataset record, stores immutable original, and parses preview.
4. User reviews schema and preview.
5. Profiler calculates quality metrics and flags potential issues.
6. User opens Data Quality and inspects issues.
7. Cleaning Studio proposes operations with impact previews.
8. User approves/rejects or changes strategies.
9. Cleaning engine applies approved operations and writes audit events.
10. User opens Analytics for summary metrics and charts.
11. Backend computes business KPIs, trends, segment comparisons, profitability, quality findings, and anomaly candidates from the active version.
12. User reviews metrics, charts, methods, source fields, severities, and limitations; no model call is made for deterministic findings.
13. With explicit consent, Gemma 4 receives computed aggregate findings and follow-up questions (not raw dataset rows) to explain evidence and suggest cautious next steps.
14. User opens AI Analyst and asks a question.
15. Orchestrator selects Tool-based, SQL, or Auto mode.
16. Validated engine executes calculations.
17. Gemma 4 explains results grounded in returned evidence.
18. User inspects chart, table, method, SQL/tool details, and warnings.
19. User exports cleaned data or a PDF report.
20. Session metadata and history are saved according to retention settings.

The sidebar provides focused Overview, Data preview, Data quality, Explore,
AI insights, AI Analyst, and Cleaning history views. Switching views does not
discard the local state of an already-open chart, Analyst result, or cleaning
review.

## 2. Business insights flow
Active dataset version → deterministic Pandas calculations → validated insight/metric/chart response → user review. Optional provider path: explicit consent → aggregate findings and question sent to Gemma 4 → structured explanation/recommendation → evidence IDs checked against computed metrics → render model prose separately from authoritative values.

## 3. Upload states
- `idle`: upload prompt and sample dataset action
- `uploading`: progress and cancel where supported
- `validating`: file type, size, and parser checks
- `profiling`: schema and quality calculations
- `ready`: preview and metrics available
- `failed`: actionable error and retry option

## 4. Cleaning flow
Detected issue → recommendation → preview impact → user decision → validated operation → apply to versioned copy → compare before/after → audit event → undo/reset option.

Never mutate the only copy of the original dataset. For destructive operations, require explicit confirmation.

## 5. Dataset retention flow
User selects Delete for a dataset → dashboard explains that originals, versions, cleaning audit records, and Analyst history will be permanently removed → user types the dataset name → backend stages stored version files, deletes related metadata, then removes the staged files (restoring them if the metadata transaction fails) → dashboard refreshes the active dataset list. This single-user prototype has no recovery or configurable retention policy.

## 6. AI Analyst flow
User question → question classification → mode selection → tool argument or SQL draft → validation → execution → result validation → explanation → chart/table render → follow-up suggestions.

### Tool-based branch
Question → Gemma 4 tool choice → Pydantic argument validation → allowlisted Python function → computed result.

### SQL branch
Question + schema → Gemma 4 SQL draft → parser/allowlist validation → DuckDB execution with limits → result rows.

### Auto branch
Use deterministic routing rules first. If uncertain, ask a clarifying question rather than guessing. If one engine fails, a single controlled fallback may be attempted and recorded.

## 7. Report flow
User downloads the active-version report → backend gathers verified profile, numeric summaries, correlations, deterministic business insights, severity, supporting metrics, and limitations → PDF generation → downloadable artifact. Model-generated narratives are not included unless a future report flow explicitly adds consent and evidence validation.

## 8. Error paths
- Unsupported file: explain accepted formats.
- Oversized file: show configured limit and alternatives.
- Ambiguous question: ask for clarification.
- Missing requested column: show available relevant columns.
- Unsafe SQL: reject and log category, do not execute.
- Model unavailable/rate limited: provide retry guidance; deterministic profiling remains usable.
- Analysis timeout: cancel work and show a smaller-query suggestion.
- Export failure: preserve session and allow retry.

## 9. User trust principles
- Show when a result is computed versus inferred.
- Display SQL/tool execution details on demand.
- Label anomaly detection as a flag for review, not proof of error.
- Distinguish correlation from causation.
- Show date range, filters, and denominator for percentages.
