# Technical Requirements Document (TRD)
## DataCraft AI Studio — AI Data Analysis Copilot

## 1. Architecture overview
React/TypeScript client → FastAPI REST API → session/dataset services → analysis orchestrator → either tool-based engine or SQL engine → verified result contract → Gemma 4 explanation → UI/report export.

PostgreSQL stores metadata and audit history. Original and transformed dataset files belong in controlled file/object storage, not in application logs.

## 2. Technology choices
- React + TypeScript + Tailwind CSS
- shadcn/ui or equivalent accessible component primitives
- FastAPI + Pydantic
- Pandas + NumPy for data operations
- DuckDB for read-only analytical SQL
- Plotly for interactive charts
- PostgreSQL + SQLAlchemy/Alembic for metadata persistence
- Gemma 4 via a provider adapter
- Pytest; frontend component and end-to-end tests
- Optional background worker for long-running jobs after MVP

## 3. Gemma 4 integration
Use a model adapter interface rather than calling the provider directly from business logic.

Suggested environment variables:
- `LLM_PROVIDER=google_genai` (or selected compatible provider)
- `GEMMA_MODEL=gemma-4-26b-a4b-it` (example hosted model ID; verify availability)
- `GEMMA_API_KEY=...`
- `LLM_TIMEOUT_SECONDS=60`
- `LLM_MAX_RETRIES=1`

Official Google-hosted API documentation currently lists `gemma-4-26b-a4b-it` and `gemma-4-31b-it`. Model availability and tool/function-calling semantics may differ across providers. Validate behavior in a small spike before committing to provider-specific features.

Use Gemma 4 for:
- Intent classification and analysis planning
- Selecting a tool from an allowlist
- Cleaning recommendation objects
- SQL drafting
- Result interpretation and follow-up suggestions

Do not use Gemma 4 as the calculator. The server executes and verifies results.

## 4. Analysis execution modes
### Tool-based
1. Build a compact schema/profile context.
2. Ask Gemma 4 to choose an allowed tool and validated arguments.
3. Validate arguments with Pydantic.
4. Execute the deterministic Python function.
5. Return structured data and calculation metadata.
6. Ask Gemma 4 for a concise explanation grounded only in the result.

Initial tool allowlist:
- `get_dataset_summary`
- `get_column_statistics`
- `group_and_aggregate`
- `calculate_time_trend`
- `detect_anomalies`
- `generate_chart`

### SQL mode
1. Send schema, column descriptions, and user question to Gemma 4.
2. Receive SQL and a short intent summary.
3. Parse and validate SQL; allow one read-only query only.
4. Ensure all referenced tables/columns belong to the active dataset.
5. Apply timeout, row cap, and resource limits.
6. Execute in DuckDB with a read-only/isolated connection or equivalent controls.
7. Return rows, query, warnings, and timing.
8. Have Gemma 4 explain only the returned result.

Reject DDL/DML, multiple statements, file/network access functions, extension installation/loading, external scans, and any query outside the dataset boundary. A simple keyword denylist is insufficient; use a SQL parser/allowlist and execution isolation.

### Auto mode
Use deterministic routing rules where possible. Prefer tools for standard profiling, cleaning, statistics, and anomaly detection. Prefer SQL for flexible grouping, filtering, joins (when multiple files are explicitly supported), and aggregations. A safe fallback can switch modes once, while preserving a clear audit trail.

## 5. Dataset handling
- Enforce configurable upload size and row/column limits.
- Validate file signatures/content and parser behavior.
- Generate server-side UUIDs; never trust user-supplied paths.
- Store original and cleaned versions separately.
- Keep column names as data; quote/normalize safely when registering tables.
- Treat all cell contents as untrusted; do not inject arbitrary rows into system prompts.
- Avoid sending whole datasets to the LLM. Send only schema, aggregate metadata, and bounded samples when necessary.

## 6. API design
Use versioned `/api/v1` routes. See `backend-schema.md` for proposed endpoints and data models. Return consistent error envelopes with a request ID.

## 7. Security
- Secrets in environment/secret manager only.
- Authentication and dataset ownership checks before production multi-user deployment.
- File access confined to server-managed storage.
- CORS restricted to the frontend origin.
- Rate limits and per-session quotas.
- Request timeouts, output limits, and structured logging.
- Never execute model-generated Python or shell commands.
- Sanitize report filenames and escape spreadsheet formula-leading values on CSV/XLSX export where appropriate.
- Provide deletion/retention controls for uploaded data.

## 8. Observability
Record request ID, dataset ID, operation type, execution mode, model identifier, latency, token/cost metadata if available, result status, and error category. Do not log secrets or full raw datasets.

## 9. Testing
- Unit tests for profiler and cleaning operations.
- Golden-data tests for numeric analysis.
- SQL safety tests including malicious and multi-statement queries.
- LLM schema/contract tests using mocked responses.
- Evaluation set for question-to-tool/SQL and final numerical accuracy.
- API integration tests for upload → profile → clean → query → export.
- UI tests for approval states, loading, errors, keyboard use, and responsive layout.

## 10. Deployment
Deploy frontend and API separately if useful. Use persistent storage for retained uploads and a managed database for metadata. Free-tier services may sleep, impose storage/CPU limits, or use ephemeral disks; do not promise permanent file retention without persistent storage.
