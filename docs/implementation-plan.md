# Implementation Plan
## DataCraft AI Studio — AI Data Analysis Copilot

## Principles
- Build a thin vertical slice first.
- Keep the original dataset immutable.
- Implement deterministic analysis before adding an LLM.
- Use Gemma 4 behind a provider adapter.
- Add the second SQL path only after the tool-based path is tested.
- Build evaluation and safety checks alongside features, not at the end.

## Phase 0 — Repository and decisions
Deliverables:
- Git repository and README
- Python virtual environment and frontend scaffold
- `.env.example`, `.gitignore`
- Pinned dependencies and formatting/linting
- Confirm model provider, model ID, quotas, and tool-call semantics

Exit criteria: frontend and backend start locally; no secrets committed.

## Phase 1 — Ingestion and profiling
Tasks:
- CSV/XLSX upload and validation
- Safe server-managed storage
- Preview endpoint
- Schema/type inference
- Missingness, duplicate, distinct-count, and descriptive statistics
- Unit tests with known fixture data

Exit criteria: profiler returns correct metrics on fixtures.

## Phase 2 — Cleaning engine
Tasks:
- Allowlisted cleaning operations
- Preview API
- Explicit approval/rejection
- Apply to versioned copy
- Before/after metrics
- Audit log and restore-original flow

Exit criteria: operations are deterministic, tested, and reversible by restoring the original version.

## Phase 3 — EDA and charts
Delivered: deterministic summary statistics, a formula-backed quality score, chart recommendations, bounded Plotly chart data, pairwise correlations, IQR anomaly candidates, validated exact-value filters, and chart data tables with CSV export.

Tasks:
- Summary statistics
- Chart recommendation rules
- Plotly chart specifications
- Filters and result tables
- Anomaly detection with clearly stated method

Exit criteria: charts use computed values and are schema-aware.

## Phase 4 — Tool-based Gemma 4 agent
Delivered: server-side Gemini REST adapter, per-request provider consent, schema-only context, strict tool-plan parsing, fixed tool allowlist, deterministic Python calculation, and source evidence in API/UI responses. A synthetic Analyst routing benchmark now covers row counts, named-column aggregates, grouped aggregates, correlations, summaries, expected computed results, and ambiguous requests that must not be guessed. Live Gemma tool-choice accuracy remains open.

Tasks:
- Model provider adapter
- Pydantic schemas for tool requests and insights
- Tool allowlist and argument validation
- Prompting with compact schema context
- Deterministic tool execution
- Evidence-grounded explanation
- Mocked model tests and evaluation dataset

Exit criteria: benchmark questions return correct computed values; invalid tool arguments are rejected.

## Phase 5 — SQL mode
Delivered: SQL drafting through the Gemma provider adapter; SQLGlot parsing/AST validation; one read-only `SELECT` restricted to `active_dataset`, known columns, and allowed functions; DuckDB execution with external access disabled, memory/timeout limits, result caps, an inspection UI, and security tests.

Tasks:
- Generate SQL from question and schema
- Parse and validate SQL
- Restrict to read-only query over active dataset
- DuckDB execution with timeout/row limits
- SQL inspection UI
- Security tests with malicious queries

Exit criteria: safe queries work and unsafe queries are blocked before execution.

## Phase 6 — Auto router and chat experience
Delivered: Auto mode routes unambiguous supported requests locally first and falls back to validated SQL when needed. Tool-based and SQL modes use Gemma where available, with clearly labeled local deterministic fallback for supported intent during provider/configuration failures; SQL templates still pass through the normal validator and DuckDB limits. The UI shows execution details and fallback warnings. Explicit provider consent is required only when a question needs model planning; clear local questions work without sending question/schema data externally. Users can opt in to persist and reopen per-question analysis results, scoped to the dataset version used. Named Analyst sessions now persist server-side, remain scoped to their dataset, display bounded transcripts, and provide up to five recent turns as provider context only when consent is enabled. Every session answer is stored with its dataset version.

Tasks:
- Deterministic mode router
- `Auto`, `Tool-based`, `SQL` selector
- Opt-in persistent per-question history and reopenable answers
- Result contract shared across both engines
- Controlled fallback and clear execution badges

Exit criteria: same question can be handled by both modes where supported, with comparable results; named sessions persist and remain dataset-scoped.

## Phase 7 — Frontend product experience
Delivered: focused client-side views for Overview, Data preview, Data quality, Explore, AI insights, AI Analyst, Analysis history, Report history, and Cleaning history; URL-addressable dataset/view state with browser back/forward navigation; grouped/collapsible responsive navigation; overview KPIs and quick actions; compact verified insight cards; dataset-aware Analyst suggestions; paginated/searchable/sortable preview with a computed field-detail panel; searchable and mode-filterable saved Analyst results; browser-local report history with historical-version regeneration; and a consistent Inter/forest-green design system with responsive loading and empty states.

Tasks:
- Broader keyboard and screen-reader testing across devices

Exit criteria: all main user journeys work without manual API calls.

## Phase 8 — Persistence, security, reports
Delivered: selectable PostgreSQL/SQLite persistence, PostgreSQL-backed Compose deployment, active-version spreadsheet-safe CSV export, PDF dataset-quality/statistics reports with deterministic business findings and compact trend/segment charts, explicit dataset deletion across metadata/history/version files with restoration on metadata failure, PostgreSQL integration coverage for upload/cleaning/exports/history/sessions/deletion, generated request IDs in response headers/error envelopes, safe generic handling for unexpected errors, frontend display of request IDs for API failures, structured JSON request logs without request bodies/query strings, atomic database-backed per-client general/AI/auth rate limits, HMACed client keys, configurable trusted proxy CIDRs with implicit Uvicorn proxy trust disabled, optional startup retention cleanup for Analyst history and inactive sessions, and application-managed multi-user accounts. Production requires a stable limiter HMAC key and an explicit trusted ingress CIDR list. Authentication uses scrypt password hashes, opaque server-side sessions in HttpOnly cookies, CSRF-token validation on mutations, authenticated frontend login/register/logout, owner-scoped dataset listing, and 404 isolation for all dataset routes. Legacy ownerless datasets remain hidden unless an explicitly configured legacy-owner email claims them.

Tasks:
- Account recovery, verified email, MFA, and identity-provider option before public production use
- Verified production ingress CIDRs and backup/restore rehearsal before public deployment
- Optional background jobs for long tasks

Exit criteria: upload → clean → analyze → export flow passes integration tests.

## Phase 9 — Evaluation and deployment
Delivered: Docker Compose configuration and a read-only deployment smoke script for checking the served frontend, API health, the authenticated dataset-list contract, and browser security headers when served by Nginx or Uvicorn. The Compose stack and its PostgreSQL integration test have been run locally. A Render single-origin Docker image/Blueprint is prepared; the image builds and passes a local production-configured smoke test. The Blueprint has not been applied or provider-validated, and public deployment smoke testing remains open.

Delivered: a repeatable offline evaluation CLI reports exact deterministic tool-routing accuracy, ambiguous-request refusal rate, and known-safe/known-blocked SQL checks using synthetic data. It requires no API key and makes no provider calls.

Tasks:
- Live-provider latency/error measurement
- Configure verified trusted ingress CIDRs; never trust arbitrary forwarded headers
- Configure off-platform dataset/PostgreSQL backups and rehearse restore
- Publish to a connected Git repository, validate/review the paid Render Blueprint, then deploy and run an end-to-end public smoke test
- Configure dedicated PostgreSQL CI; local integration has passed against Compose
- README, screenshots, architecture diagram, demo dataset, limitations

Exit criteria: reproducible setup, passing tests, live demo, and honest documented limitations. The local deployment smoke check passes; a public deployment has not been tested.

## Phase 10 — AI-generated business insights
Delivered: deterministic active-version KPI, trend, segment, profitability, data-quality, and IQR calculations; evidence-linked metric and chart responses; explicit-consent Gemma explanations and follow-ups; responsive insight cards; and focused calculation, provider, API, and UI tests. Model narratives are validated for schema and evidence IDs, while metric calculations remain Python-derived. When Gemma is unavailable, the API provides labeled deterministic summaries and conservative evidence review guidance instead of losing the calculated findings.

Delivered: a synthetic benchmark suite now checks expected-finding recall and numeric values within 0.01 for retail KPIs/trends/regions/margin, cost-based estimates, generic numeric data, ambiguous financial names, and IQR candidates. Business KPI matching uses whole name tokens to avoid false positives such as `wholesale` → sales. It uses no provider calls or real customer data.

Remaining: evaluate Gemma explanation/recommendation quality separately against a reviewed benchmark, refine column-role inference using user feedback, and consider saved insight snapshots/history.

## Suggested MVP order
1. Upload and profile
2. Cleaning with approvals
3. EDA and charts
4. Tool-based analysis
5. SQL analysis
6. UI polish and persistence
7. Reports and deployment

## Definition of done for every feature
- Tests added
- Input validation present
- Error state designed
- Logs do not leak secrets or raw data
- API contract documented
- UI loading/empty/success/failure states handled
- Evaluation impact recorded where relevant
