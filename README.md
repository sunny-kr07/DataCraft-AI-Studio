# DataCraft AI Studio — AI Data Analysis Copilot

DataCraft AI Studio turns a CSV or Excel workbook into a deterministic, inspectable analysis workspace. Implemented milestones cover validated uploads, schema inference, searchable previews, data-quality profiling, approval-based versioned cleaning, and schema-aware exploratory analytics.

## Implemented scope

- CSV and `.xlsx` ingestion (UTF-8 CSV only), with file, row, column, and expanded-workbook limits.
- Generated storage identifiers; original files are preserved and can be downloaded unchanged.
- SQLite-backed local metadata and a server-managed upload directory.
- Preview, inferred column roles/types, missingness, duplicate rows, distinct counts, and numeric summaries.
- Responsive dataset workspace, sample retail data, and computed completeness chart.
- Workspace views for Overview, Data preview, Data quality, Explore, AI insights, AI Analyst, Analysis history, Report history, and Cleaning history, with grouped/collapsible navigation, bookmarkable dataset/view URLs, browser back/forward support, and retained local state for visited analysis panels.
- Paginated and searchable data preview with client-side column sorting and highlighted missing values; charts use readable Inter typography and responsive layouts.
- Overview includes key dataset metrics, next-step shortcuts, and compact calculated business findings. Full insight cards distinguish verified calculations from optional AI-assisted hypotheses.
- Deterministic cleaning suggestions for missing values (median/mode), text whitespace, and exact duplicates.
- Before/after previews; proposals must be explicitly approved before they can be applied.
- New immutable dataset versions, restore-original as a new version, and before/after metrics in the audit log.
- A non-destructive **Clear session** dashboard action. It clears the active view for the current browser tab without deleting saved data.
- EDA summary statistics, a documented data-quality score, numeric correlations, and schema-aware chart recommendations.
- Validated bar, line, scatter, and histogram APIs with bounded results and deterministic chart rendering.
- Exact-value category filters and a chart-data table with CSV export.
- IQR anomaly candidates with row references and explicit review-only wording.
- Automatic business insights from deterministic active-version calculations: revenue/profit/cost and quantity KPIs where columns support them, monthly trends, grouped regional/customer/product performance, profitability ratios, data-quality findings, and IQR review candidates. Generic numeric columns are not mislabeled as business metrics.
- Premium insight cards with supporting metrics, bounded charts, severity, calculation/source details, limitations, and explicit opt-in Gemma explanations and follow-up answers with evidence references.
- An AI Analyst with local deterministic routing for clear questions, and Gemma planning for less direct questions; calculations always run through validated Python tools or DuckDB.
- Auto, Tool-based, and SQL Analyst modes; provider failures use clearly labeled deterministic routes/templates only when a question has an unambiguous supported interpretation. Ambiguous requests are not guessed.
- Read-only DuckDB execution with SQLGlot parsing, active-dataset/column/function allowlists, external access disabled, a five-second timeout, memory cap, and 500-row response cap.
- Named Analyst sessions with server-persisted turns, dataset isolation, version-aware transcripts, and up to five bounded prior turns for consented provider planning.
- Opt-in local Analyst history with reopenable evidence and results, scoped to the dataset and version used for each question.
- Dedicated Analyst history view with search and execution-mode filters.
- Browser-local report download history with version-specific report regeneration.
- Active-version CSV export with spreadsheet-formula escaping, plus downloadable PDF quality/profile/statistics/correlation reports.

The workspace now supports self-service accounts with salted scrypt password hashes, opaque server-side sessions in HttpOnly cookies, CSRF protection for mutations, and per-user dataset isolation. Registration is open; email verification, password recovery, MFA, and account deletion are not implemented. PostgreSQL persistence is supported alongside the default SQLite local mode. Analyst history retention is configurable; deterministic business-insight calculations have a synthetic benchmark suite.

The API applies configurable general, AI, and account rate limits (120 requests/minute, 15/minute, and 10/minute by default) using atomic fixed-window counters in the configured metadata database. PostgreSQL deployments therefore share counters across application instances. Client addresses are HMACed with `INSIGHTAI_RATE_LIMIT_HASH_KEY` before storage; production requires this stable secret. Rate-limit checks fail closed if the metadata database is unavailable.

Forwarded client/protocol headers are ignored unless the immediate peer belongs to a network in `INSIGHTAI_TRUSTED_PROXY_CIDRS`. Uvicorn's implicit proxy-header trust is disabled so a request cannot bypass that check. Production startup requires an explicit proxy CIDR list; configure only the exact ingress networks you have verified, never `*` or `0.0.0.0/0`. Set `INSIGHTAI_HISTORY_RETENTION_DAYS` to a positive number to remove older saved Analyst answers and inactive named sessions at application startup; `0` (the default) retains history indefinitely. Dataset files, versions, and cleaning audit logs are not affected by this setting.

Datasets created before accounts existed have no owner and are hidden from everyone. To adopt them, set `INSIGHTAI_LEGACY_OWNER_EMAIL` to the email of the account that should own them; that matching account claims all unowned datasets the next time it registers or signs in. Left empty (the default), nobody claims them automatically, so open registration cannot hand old data to an arbitrary first visitor. Production must set `INSIGHTAI_ENV=production` and `INSIGHTAI_COOKIE_SECURE=true` behind HTTPS.

## Local setup

Requirements: Python 3.11+, Node.js 20+, and npm.

```bash
cp .env.example .env
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
cd frontend
npm ci
cd ..
```

In separate terminals, load the root environment file and start the API and frontend:

```bash
set -a
source .env
set +a
source .venv/bin/activate
cd backend
uvicorn app.main:app --reload --port 8001 --no-proxy-headers
```

```bash
set -a
source .env
set +a
cd frontend
npm run dev -- --port 5174
```

Open <http://localhost:5174>. The backend runs on port `8001` to avoid the common local port `8000`; the Vite development proxy forwards `/api` requests there by default. Change `INSIGHTAI_API_PROXY` if you use another backend address. API docs are available at <http://localhost:8001/docs>.

Uploaded files and SQLite metadata are stored in the repository's `./data` directory by default, independent of the working directory. An empty `DATABASE_URL` keeps local SQLite mode; set it to a PostgreSQL URL to use PostgreSQL metadata instead. The backend creates its schema at startup. `INSIGHTAI_DATA_DIR` controls uploaded file/version storage independently of the metadata database. Upload limits are configured with `INSIGHTAI_MAX_UPLOAD_BYTES`, `INSIGHTAI_MAX_ROWS`, and `INSIGHTAI_MAX_COLUMNS`. The API permits the Vite origin by default; configure `INSIGHTAI_CORS_ORIGINS` for another local frontend origin.

Example local PostgreSQL URL (replace credentials and URL-encode special characters):

```env
DATABASE_URL=postgresql://insightai:your-password@localhost:5432/insightai
```

Changing the metadata database does not migrate existing SQLite records. Back up and migrate existing metadata before switching a populated workspace.

## Docker

Build and run the containerized frontend/API with PostgreSQL metadata and persistent file/database volumes:

```bash
docker compose up --build
```

Open <http://localhost:3000>. `docker compose down` stops the services; uploaded files remain in `insightai-data` and PostgreSQL metadata remains in `insightai-postgres`. The sample `POSTGRES_PASSWORD` is only for local development; replace it with a strong secret outside local development. Existing SQLite Compose metadata is not migrated automatically. The application stores files on a local volume; production deployments should use durable object storage and configure PostgreSQL backups, TLS, and secret management.

The Compose Nginx frontend sets basic browser security headers and allows up to 130 seconds for API responses, above the backend provider timeout limit. TLS is not terminated by this Compose stack; use HTTPS at a trusted reverse proxy and enable secure cookies (`INSIGHTAI_ENV=production` and `INSIGHTAI_COOKIE_SECURE=true`) when deploying behind it.

Run a read-only deployment smoke check against Docker Compose or the local Vite UI:

```bash
python scripts/deployment_smoke.py --base-url http://localhost:3000
# Local development:
python scripts/deployment_smoke.py --base-url http://127.0.0.1:5174
```

The check confirms the UI app shell, frontend-to-API health proxy, that dataset listing requires authentication, and (when served by Nginx or Uvicorn) the configured browser security headers. It does not create, modify, or delete datasets.

## Render deployment (prepared, not deployed)

[`render.yaml`](render.yaml) defines a single Docker web service that serves the React app and FastAPI API from one origin, a private managed PostgreSQL database, and a 10 GB persistent disk mounted at `/data`. The single-origin setup preserves the app's same-origin session-cookie behavior. [`Dockerfile.render`](Dockerfile.render) builds the frontend and runs the API as a non-root user; the disk holds uploaded dataset files while PostgreSQL holds metadata.

This Blueprint has only been parsed and tested as a local Docker image; it has **not** been applied or deployed. It requests paid Render plans (`1c-2g` web service and `0.5c-1g` database), plus persistent storage. Review current Render pricing, region availability, and the Blueprint in your Render account before provisioning. This workspace has no Git metadata, so first publish the project to a connected Git repository. Then create a Render Blueprint from that repository and provide `INSIGHTAI_TRUSTED_PROXY_CIDRS` with the verified ingress CIDRs; the app intentionally refuses production startup when this is missing. Do not guess or broadly trust proxy ranges. The Blueprint generates a stable rate-limit HMAC secret. Add `GEMMA_API_KEY` as a server-side secret only if enabling provider calls; keep it out of source, build arguments, and client-side variables.

Render documents [daily encrypted snapshots for persistent disks](https://render.com/docs/disks#disk-snapshots) (seven-day availability) and [point-in-time recovery for paid PostgreSQL](https://render.com/docs/postgresql-backups), with recovery window depending on workspace plan. Before production use, confirm current retention/pricing in the dashboard, create an off-platform backup of uploaded files and a logical database export, and rehearse restoring both. Backups contain user data and must be access-controlled. After deployment, run `scripts/deployment_smoke.py --base-url https://<your-render-service>` and separately verify authenticated upload, cleaning/versioning, analysis, export, persistence across restarts, and backup/recovery. Public testing and a restore rehearsal remain outstanding.

## API

- `GET /api/v1/health`
- `POST /api/v1/auth/register` — create an account with an email and password of at least 12 characters; sets the session and CSRF cookies.
- `POST /api/v1/auth/login` — authenticate with email and password; sets fresh session and CSRF cookies.
- `GET /api/v1/auth/me` — current account; requires a valid session cookie.
- `POST /api/v1/auth/logout` — revoke current session; requires session cookie and CSRF header.
- `POST /api/v1/datasets` — multipart field `file`
- `GET /api/v1/datasets`
- `GET /api/v1/datasets/{dataset_id}`
- `DELETE /api/v1/datasets/{dataset_id}` — permanently deletes the original upload, all versions, cleaning audit records, and Analyst history. The dashboard requires typing the dataset name to confirm.
- `GET /api/v1/datasets/{dataset_id}/preview?limit=25&offset=0`
- `GET /api/v1/datasets/{dataset_id}/profile`
- `GET /api/v1/datasets/{dataset_id}/analytics` — descriptive statistics, quality score, correlations, and chart recommendations
- `POST /api/v1/datasets/{dataset_id}/charts` — validated chart specification (`bar`, `line`, `scatter`, or `histogram`); optionally accepts an exact categorical filter (`filter_column` and `filter_value`)
- `POST /api/v1/datasets/{dataset_id}/anomalies` — IQR anomaly candidates; optional JSON body `{"columns":["revenue"]}`
- `GET /api/v1/datasets/{dataset_id}/business-insights` — deterministic business findings from the active dataset version; no model call.
- `POST /api/v1/datasets/{dataset_id}/business-insights/explanations` — Gemma explanation/recommendation for calculated findings; requires `{"provider_data_consent":true}`.
- `POST /api/v1/datasets/{dataset_id}/business-insights/follow-up` — evidence-limited follow-up; requires `{"question":"What should I review?","provider_data_consent":true}`.
- `POST /api/v1/datasets/{dataset_id}/analyst` — consent-gated Gemma analysis; body: `{"question":"What is the average revenue?","provider_data_consent":true,"mode":"auto"}`. Modes: `auto`, `tool`, or `sql`; defaults to `tool`.
- `GET /api/v1/datasets/{dataset_id}/analyst/sessions` — list named sessions for this dataset.
- `POST /api/v1/datasets/{dataset_id}/analyst/sessions` — create a named session; body: `{"title":"Revenue follow-up"}`.
- `GET /api/v1/datasets/{dataset_id}/analyst/sessions/{session_id}` — reopen a session and its last 100 turns.
- `GET /api/v1/datasets/{dataset_id}/download` — original file, byte-for-byte
- `GET /api/v1/datasets/{dataset_id}/export.csv` — active version as spreadsheet-safe CSV; text values beginning with formula markers are escaped.
- `GET /api/v1/datasets/{dataset_id}/report.pdf` — downloadable summary of active-version quality, schema, numeric statistics, correlations, deterministic business insights, severity, supporting metrics, and compact trend/segment charts. Pass `?version=N` to regenerate the report for an existing version. Model-generated narratives are not included.
- `GET /api/v1/datasets/{dataset_id}/versions`
- `POST /api/v1/datasets/{dataset_id}/cleaning/proposals`
- `POST /api/v1/datasets/{dataset_id}/cleaning/preview`
- `POST /api/v1/datasets/{dataset_id}/cleaning/operations/{operation_id}/approve`
- `POST /api/v1/datasets/{dataset_id}/cleaning/operations/{operation_id}/reject`
- `POST /api/v1/datasets/{dataset_id}/cleaning/apply`
- `GET /api/v1/datasets/{dataset_id}/cleaning/log`
- `POST /api/v1/datasets/{dataset_id}/restore-original`

All endpoints other than health and account registration/login require an authenticated session. Mutating requests also require the CSRF cookie value in `X-CSRF-Token`; the frontend client does this automatically. Dataset APIs return 404 for datasets owned by another user. Every API response includes an `X-Request-ID` header. Errors use an `{ "error": { "code": "...", "message": "...", "request_id": "..." } }` envelope with the same ID; unexpected server errors return a generic message without internal exception details. Profiling values are calculated by Pandas/NumPy; no LLM output is used for metrics.

## Tests and checks

```bash
cd backend
python -m pytest
python -m pytest tests/test_business_insights_benchmark.py -v
python -m pytest tests/test_analyst_benchmark.py -v
INSIGHTAI_TEST_DATABASE_URL='postgresql://user:password@localhost:5432/insightai_test' python -m pytest tests/test_postgres_integration.py
cd ../frontend
npm test
npm run lint
npm run build
```

Run the offline Analyst evaluation from the project root (synthetic data only; no provider call):

```bash
PYTHONPATH=backend ./.venv/bin/python scripts/run_analyst_evaluation.py
```

The JSON report measures exact deterministic tool routing, refusal of ambiguous questions, and pass/reject behavior for a small known-safe/known-blocked SQL set. It is a regression check, not proof of SQL security or a live Gemma quality/latency evaluation.

## Architecture and safeguards

- Uploads are read with a strict size cap; extensions are checked against file structure, CSV encoding is validated, and `.xlsx` expansion size/compression ratio is bounded.
- Storage uses server-generated UUID filenames rather than client-provided paths.
- The source file is written atomically and never overwritten by profiling.
- Model-generated Python/shell execution is not exposed. SQL is parsed and constrained before read-only execution. Authentication uses application-managed scrypt password hashes and opaque server-side sessions; it is not a substitute for email verification, MFA, or production identity-provider review.
- The quality score is `70% completeness + 30% duplicate-free rows`. Correlations are pairwise Pearson coefficients. Anomalies use the 1.5×IQR rule and are candidates for review, not confirmed errors.
- Chart requests accept only known columns with compatible inferred types. Results are bounded; large scatter/time-series results are deterministically sampled.
- The AI Analyst sends the user's question and column names/types to Google Gemini only after explicit per-question consent when model planning is needed. For a named session, consent also covers up to five recent session questions and bounded answers, which can include computed results. Dataset rows/cell values are not automatically attached; users should not include sensitive values in questions. The model proposes a constrained tool or SQL query; calculations/results come from Python or DuckDB. Clear questions can route locally, and fixed SQL fallback templates are validated by the same SQL checks.
- Business-insight calculations and charts come from Python over the active version. Gemma explanations/follow-ups are separate, require explicit consent, and receive computed aggregate findings (including grouped labels), not raw dataset rows. Returned evidence IDs are checked against the computed metrics; model prose is advisory and does not replace the displayed calculations. If Gemma is unavailable, the UI labels deterministic summaries and review guidance rather than presenting them as generated prose.
- SQL accepts one `SELECT` over `active_dataset`, checks all identifiers and functions, blocks joins/CTEs/subqueries/table functions, disables DuckDB external access, and caps query time, memory, and returned rows. The generated SQL is returned for inspection.
- The analyst provider key is read from `GEMMA_API_KEY` on the server. If it is unset, common supported analyses and SQL templates can still run locally; requests without a safe deterministic interpretation return an explicit provider error.
- Dataset deletion removes associated metadata and every stored version file. Files are staged before metadata deletion and restored if the metadata transaction fails. The dashboard requires an exact dataset-name confirmation; deletion is permanent and has no recovery path.
- API responses include a generated request ID header; error envelopes contain the same ID. API-backed UI error messages display that ID for support reports. Unexpected errors are logged with the ID and exception type, while clients receive a generic message without exception details.
- API request logs are structured JSON and contain only request ID, method, route template, status, and elapsed time. Database-backed per-client rate limits return a standard 429 error and `Retry-After`; PostgreSQL shares the atomic counters across application instances.
- SQLite is the local default; set `DATABASE_URL` to PostgreSQL for relational metadata persistence. `docker compose up --build` provisions PostgreSQL and separate persistent volumes for metadata and uploaded dataset files. The PostgreSQL integration test exercises upload, approved cleaning/versioning, exports, and analyst history.
- User records, hashed sessions, and dataset owner IDs are persisted in the metadata database. Existing ownerless datasets remain hidden unless `INSIGHTAI_LEGACY_OWNER_EMAIL` matches an account; changing metadata storage does not migrate owner identities or assign ownership automatically.
- One-off Analyst history is stored in the configured metadata database only when the user opts in for that question. Named-session turns are saved automatically and remain scoped to their dataset. Both retain bounded responses, including SQL result rows, so saved answers can be reopened. Use the dashboard's clear-session control to clear the active browser view; it does not delete saved history or named sessions.
- `INSIGHTAI_HISTORY_RETENTION_DAYS=0` keeps saved Analyst history indefinitely by default. When set to a positive number, startup cleanup removes old one-off results and old named sessions/turns from the metadata database; it never deletes datasets, version files, or cleaning audit logs.
- Dataset access is isolated by authenticated account, but local files/database are not encrypted at rest. Do not use this prototype for sensitive production datasets without further deployment/security review.

## Roadmap / remaining requirements

1. Publish the project to a connected Git repository, validate the prepared Render Blueprint in Render, review its paid-resource pricing, then deploy and run an end-to-end public smoke test. No public deployment exists yet.
2. Configure a dedicated PostgreSQL test database for repeatable CI; local Compose PostgreSQL integration passed using a uniquely named temporary schema.
3. Before public use, configure verified trusted ingress CIDRs and the generated rate-limit HMAC secret in Render; arrange off-platform database/file backups and rehearse restoring them. Add a dedicated gateway with stable proxy ranges if the host does not provide verifiable ingress CIDRs.
4. Evaluate live Gemma explanations and tool choices on a reviewed benchmark with accuracy, latency, and failure metrics; the checked-in offline benchmark does not make provider calls.

Account lifecycle hardening (email verification, password recovery, MFA, and identity-provider integration) is intentionally out of scope for this portfolio build. The current account system is suitable for local demonstration/testing only and is not represented as production-ready.

The provider adapter uses the Gemini `generateContent` REST API and validates constrained tool/SQL proposals before execution. Gemma 4 model availability is documented by [Google](https://ai.google.dev/gemma/docs/core/gemma_on_gemini_api); verify quotas, retention policy, and the current provider contract before deployment. Keep the provider key server-side and see [`docs/gemma-4-integration.md`](docs/gemma-4-integration.md).
