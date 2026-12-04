# DataCraft AI Studio Project Handover

**Purpose:** Give a new coding agent a verified, codebase-specific starting point.  
**Project root:** repository/workspace root; this workspace currently has no Git metadata.  
**Application/API version:** `0.1.0` (backend constant); frontend package version is `0.0.0`.

## 1. Overview

DataCraft AI Studio is a multi-user AI-assisted analytics workspace for taking CSV or Excel files through preview, deterministic profiling, reviewed cleaning, exploratory analysis, business insights, natural-language analysis, and report/export. Each dataset belongs to an authenticated account.

The central trust constraint is: **the model may plan or explain, but Python/Pandas or validated DuckDB SQL computes the results.** Model-generated Python and shell commands are never executed. Model planning and explanation require explicit user consent; raw dataset rows are not sent as provider context.

The product requirements describe a retail-sales-oriented portfolio MVP, while the implementation is deliberately schema-aware and does not assume every dataset contains sales columns.

## 2. Stack and verified versions

| Area | Actual implementation |
|---|---|
| Frontend | React + TypeScript + Vite; Tailwind CSS 4 via the Vite plugin; Plotly; Lucide icons |
| Frontend testing/lint | Vitest + Testing Library + jsdom; Oxlint |
| API | FastAPI + Pydantic v2, served by Uvicorn |
| Tabular processing | Pandas + NumPy |
| Analytical SQL | DuckDB, validated before execution with SQLGlot |
| Metadata persistence | SQLite by default; PostgreSQL through psycopg when `DATABASE_URL` is set |
| Reports and uploads | ReportLab PDF generation; Pandas/openpyxl CSV/XLSX ingestion |
| AI provider | Server-side Google Gemini `generateContent` REST API adapter; configured model defaults to `gemma-4-26b-a4b-it` |
| Containers | Docker Compose, PostgreSQL 17 Alpine, Python 3.13 slim backend, Node 24 build stage, Nginx 1.27 Alpine frontend |

`frontend/package-lock.json` resolves React/React DOM 19.3.1, Vite 8.3.5, TypeScript 7.0.2, Tailwind 4.3.3, Plotly.js 4.1.2, and Vitest 5.0.5. The frontend package manifest uses semver ranges, so the lockfile is the authority for exact npm installs.

`backend/requirements.txt` specifies ranges, not exact pins. The existing `.venv` currently has Python 3.13.5, FastAPI 0.162.0, Pydantic 2.14.1, Pandas 3.1.0, NumPy 2.5.4, DuckDB 1.5.6, SQLGlot 29.0.1, psycopg 3.3.6, Uvicorn 0.54.0, and ReportLab 4.5.1. These are observations of the current environment, not guaranteed versions for a fresh install.

The TRD mentions shadcn/ui, SQLAlchemy, and Alembic as possible/proposed choices; **they are not the current implementation**. Persistence is implemented directly in `backend/app/storage.py`.

## 3. Project structure and important files

```text
.
├── README.md
├── PROJECT_HANDOVER.md             # This handover
├── .env.example                    # Safe placeholders/default settings; never put secrets here
├── .dockerignore
├── docker-compose.yml
├── Dockerfile.render               # Single-origin Render image build
├── render.yaml                     # Render Blueprint; paid resources, not applied
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py                 # FastAPI routes, startup, validation, middleware
│   │   ├── schemas.py              # Pydantic request/response contracts
│   │   ├── storage.py              # SQLite/PostgreSQL metadata and history persistence
│   │   ├── profiling.py            # Schema inference, preview, quality metrics
│   │   ├── cleaning.py             # Cleaning proposals and allowlisted operations
│   │   ├── analytics.py            # Summary, chart construction, IQR anomaly candidates
│   │   ├── business_insights.py    # Deterministic KPI/trend/segment insights
│   │   ├── analyst.py              # Deterministic plans, tools, orchestration
│   │   ├── sql_analysis.py         # SQLGlot validation and bounded DuckDB execution
│   │   ├── llm_provider.py         # Gemini REST adapter and validated model contracts
│   │   ├── csv_export.py           # Active-version spreadsheet-safe CSV export
│   │   └── reports.py              # Deterministic PDF report generation
│   └── tests/                     # Unit, API, benchmark, and optional PostgreSQL tests
├── frontend/
│   ├── package.json / package-lock.json
│   ├── vite.config.ts              # Vite dev API proxy and Vitest config
│   ├── Dockerfile / nginx.conf
│   └── src/
│       ├── App.tsx / App.css       # Workspace shell, navigation, dataset flows
│       ├── AiAnalyst.tsx           # Analyst modes, named sessions, history UI
│       ├── BusinessInsights.tsx    # Computed insight cards and consented explanations
│       ├── EdaExplorer.tsx          # Charts, statistics, correlations, anomalies
│       ├── CleaningStudio.tsx       # Proposal review, approval, application/history
│       ├── CompletenessChart.tsx
│       ├── apiClient.ts
│       ├── index.css               # Tailwind import and design tokens
│       └── *.test.ts(x)            # Component and API client tests
├── docs/                           # PRD, TRD, API schema, design, flow, model, roadmap
├── scripts/deployment_smoke.py     # Read-only frontend/proxy/health/list smoke test
└── pytest.ini
```

`data/` currently contains local runtime state and is ignored by `.gitignore`; it is not source. Do not copy or disclose its dataset/database contents. `frontend/node_modules`, `frontend/dist`, `.venv`, and caches are generated dependencies/build artifacts.

## 4. Architecture, data, and API

**Request/data flow:** React SPA → `/api/v1` FastAPI → storage and analysis modules → Python tools or constrained DuckDB → structured results/evidence → optional consented Gemma explanation. The Vite dev server proxies API requests to `http://localhost:8001`; the Nginx container proxies `/api/` to the backend.

- CSV uploads must be UTF-8. XLSX uploads are structurally checked and bounded by upload size, row/column counts, expanded workbook size, and compression ratio. Default `.env.example` limits are 20 MiB, 100,000 rows, and 200 columns.
- Dataset and version filenames are generated by the server. Original uploads are preserved; cleaning creates a versioned copy. Restore-original creates/restores a version through the same controlled flow.
- Local mode stores metadata in SQLite under `INSIGHTAI_DATA_DIR` (default `./data`) and files under its `uploads/` subdirectory. A PostgreSQL URL switches metadata storage; it does not migrate an existing SQLite database.
- DuckDB is used for read-only analytical SQL, not as the metadata database. SQL is parsed/validated against the active dataset and known schema; joins, CTEs, subqueries, external access, and non-SELECT operations are constrained/blocked. Execution has a five-second timeout, memory cap, and 500-row result cap.
- PDF reports and CSV downloads are generated from the active dataset/version. CSV export includes spreadsheet-formula escaping.
- Analysis history can be opt-in per question; named Analyst session turns persist server-side and are dataset-scoped. The browser's clear-session control clears the active view only; it does not delete saved server-side history. Report download history is browser-local.

### Implemented routes

All routes are under `/api/v1`:

- `GET /health`
- Datasets: `POST /datasets`, `GET /datasets`, `GET /datasets/{id}`, `DELETE /datasets/{id}`, `GET /datasets/{id}/preview`, `GET /datasets/{id}/profile`, `GET /datasets/{id}/download`, `GET /datasets/{id}/export.csv`, `GET /datasets/{id}/report.pdf`, `GET /datasets/{id}/versions`, `POST /datasets/{id}/restore-original`
- Analytics: `GET /datasets/{id}/analytics`, `POST /datasets/{id}/charts`, `POST /datasets/{id}/anomalies`
- Cleaning: `POST /datasets/{id}/cleaning/proposals`, `/cleaning/preview`, `/cleaning/operations/{operation_id}/approve`, `/cleaning/operations/{operation_id}/reject`, `/cleaning/apply`; `GET /datasets/{id}/cleaning/log`
- Business insights: `GET /datasets/{id}/business-insights`; consented `POST .../business-insights/explanations` and `.../business-insights/follow-up`
- Analyst: `POST /datasets/{id}/analyst`; `GET`/`POST /datasets/{id}/analyst/sessions`; `GET /datasets/{id}/analyst/sessions/{session_id}`; `GET /datasets/{id}/analyst/history` and `/history/{analysis_id}`

Errors use a request-ID envelope and include `X-Request-ID`. Middleware logs request ID, method, route template, status, and duration, not query strings or request bodies.

## 5. Implemented functionality and status

**Implemented in source:**

- CSV/XLSX upload, validation, sample/preview experience, schema/type/role inference, missingness, duplicate/distinct counts, and numerical profiling.
- Non-destructive cleaning proposals for missing values, whitespace, and exact duplicates; impact preview; explicit approve/reject; versioned apply; before/after audit metrics; restore original.
- Responsive data-quality and EDA screens; deterministic summary statistics, quality score, correlation, schema-aware charts, exact-value filters, chart table/CSV, and IQR anomaly candidates.
- Deterministic business metrics/trends/segments/profitability and data-quality insights, with evidence IDs and provider explanations/follow-ups only on explicit consent.
- Analyst Auto, Tool-based, and SQL modes; local deterministic routing where unambiguous; Pydantic-validated model planning; constrained SQL; calculated answers and evidence; visibly labeled fallback behavior.
- Dataset-scoped named Analyst sessions with bounded recent conversation context for consented provider requests; optional one-off history.
- CSV/PDF exports; dataset deletion with associated versions/history/audit metadata; browser-local report history.
- Configurable DB-backed atomic fixed-window rate limiting (default 120 general, 15 AI, 10 auth requests per minute per client), HMACed client keys, request IDs, privacy-conscious request logs, and optional history cleanup at startup.
- Account registration/login/logout and current-user APIs; salted scrypt password hashes; opaque server-side sessions in HttpOnly cookies; CSRF cookie/header validation on mutations; per-client auth rate limiting; production guard requiring secure cookies; per-user dataset listing and access isolation. The frontend provides login/register, sign-out, and user-scoped browser report history.
- Docker Compose with PostgreSQL and persistent local volumes; read-only deployment smoke script.
- Nginx frontend configuration adds nosniff/frame/referrer/permissions headers and a 130-second API upstream timeout to cover the backend's maximum configured model-provider timeout. TLS termination is not included in Compose.

**UI:** Dashboard views are Overview, Data preview, Data quality, Explore, AI insights, AI Analyst, Analysis history, Report history, and Cleaning history. Dataset/view are URL query parameters with browser navigation support. Navigation is collapsible on desktop and a mobile drawer; the sidebar scrolls independently. Visited analysis views retain local state. UI styling uses Inter/system sans-serif, Tailwind CSS, a light canvas/surface, forest green/emerald/sage/mint tokens, rounded bordered cards, subtle shadows, and responsive charts/tables. The implementation uses a custom component system rather than shadcn/ui.

## 6. Incomplete work, known limitations, and verification

### Remaining work from the implementation roadmap

1. **Production proxy configuration:** shared database-backed limiting is implemented and tested. Render production startup now requires a stable rate-limit HMAC secret and verified `INSIGHTAI_TRUSTED_PROXY_CIDRS`; supply exact ingress CIDRs before deployment. If the host cannot provide stable/verifiable ingress ranges, place a trusted gateway with stable ranges in front rather than trusting arbitrary forwarded headers.
2. **Live Gemma evaluation:** the provider is wired and a key is configured locally, but real provider latency, availability, tool-selection accuracy, and explanation quality have not been independently evaluated with a reviewed benchmark. An offline synthetic evaluation now measures deterministic routing, ambiguity refusal, and known SQL allow/block cases; it does not call Gemma or prove general SQL safety.
3. **Render deployment:** a single-origin Docker image and Blueprint are prepared. The image passed a local build and smoke test, but the Blueprint has not been applied, Render CLI validation was unavailable, and no public deployment exists. This workspace has no Git metadata; publish it to a connected repository first and review the Blueprint's paid plans before provisioning.
4. **PostgreSQL CI:** the PostgreSQL integration test passed locally against the Compose database using a uniquely named temporary schema; configure a dedicated test DB for CI.
5. **Backups and recovery:** Render documents daily encrypted persistent-disk snapshots and PITR for paid PostgreSQL, but external backups and a restore rehearsal have not been performed.
6. **Optional roadmap:** background jobs for long-running work, improved column-role inference using feedback, and saved insight snapshots/history.

### Known constraints / risks

- Authentication and per-dataset user isolation are implemented, but local files/database are not encrypted at rest; do not use with sensitive production data without further review.
- Ownerless datasets from before account creation remain hidden. They are claimed only when the registering/signing-in user's normalized email matches the operator-configured `INSIGHTAI_LEGACY_OWNER_EMAIL`; do not set it to an untrusted address.
- Account lifecycle is incomplete: no email verification, password reset/recovery, MFA, or identity-provider integration. Open registration is not by itself production account security.
- Data and DB storage are local files/volumes. Render documents daily encrypted persistent-disk snapshots and PITR for paid PostgreSQL, but external backups and a restore rehearsal have not been performed. TLS is platform-terminated; secret management and deletion/retention policy still need operator review.
- `INSIGHTAI_HISTORY_RETENTION_DAYS=0` means saved Analyst history remains indefinitely; positive values clean Analyst history/sessions at startup only. Dataset files, versions, and cleaning logs are not pruned by this setting.
- Explicit provider consent covers question/schema and, in a named session, up to five bounded prior turns which may include computed results. Business insight explanations receive computed findings (including grouped labels), not raw rows. Users should not put sensitive data in prompts.
- The PDF specification at `docs/overall-project.pdf` exists but could not be text-extracted in this environment (no `pdftotext` or Python PDF extraction package). The Markdown product/technical docs were inspected; PDF-only requirements are therefore unverified.
- There is no `.git` directory at the workspace root, so branch, commit, and clean/dirty working-tree status cannot be established.

### Latest local validation

- Backend: `PYTHONPATH=backend ./.venv/bin/python -m pytest -q` → **298 passed, 1 skipped**, one Starlette/httpx deprecation warning. The skipped case is PostgreSQL integration in the host suite because no test database URL is configured; the PostgreSQL integration test also passed separately inside the rebuilt Compose backend using a temporary isolated schema. Auth tests cover session/CSRF behavior, owner isolation across every dataset-scoped route, ownerless legacy handling, SQLite migration, and secure-cookie production config.
- Frontend after account/ownership work: `cd frontend && npm test -- --reporter=dot` → **6 test files, 29 tests passed**.
- Frontend build: `cd frontend && npm run build` → passed; Vite warns that one minified Plotly-related chunk exceeds 500 kB.
- Frontend lint: `cd frontend && npm run lint` → passed after documenting the intentional account-scoped local-storage hydration effect.
- Docker Compose configuration parsed and the local stack started successfully: backend and PostgreSQL healthy, frontend served on port 3000. Smoke tests passed and expected Nginx browser security headers were present.
- This is local test/build evidence only; it does not establish live Gemma or public deployment behavior.
- `PYTHONPATH=backend ./.venv/bin/python scripts/run_analyst_evaluation.py` reports local synthetic benchmark metrics without provider calls.
- `docker build -f Dockerfile.render -t datacraft-render-validation:local .` passed. The image ran with production cookie settings and `PORT=10000`; the read-only smoke script passed the UI shell, health, auth, and browser-security-header checks. This caught and fixed the packaged frontend path (`INSIGHTAI_FRONTEND_DIR=/app/frontend/dist`).
- The Render YAML parses locally. The Render CLI is unavailable, so provider-side Blueprint validation remains unverified. No cloud resources have been provisioned and no public URL exists.
- `scripts/deployment_smoke.py` now checks browser security headers when served by either Nginx or Uvicorn.
- The new shared rate limiter, proxy trust checks, and production startup guards pass the backend suite. The rebuilt Compose app and PostgreSQL integration test pass; request counters persist in the DB and IPs are HMACed. No trusted external proxy CIDRs are configured locally because Compose is development mode. Production proxy CIDRs and off-platform backups/restore still require operator configuration and verification.

Account-lifecycle extensions (email verification, password recovery, MFA, and external identity providers) are intentionally excluded from the current portfolio scope. The existing account system is for local demonstration/testing and is not claimed to be production-ready.

## 7. Environment and secrets

Copy `.env.example` to `.env`. The real `.env` is ignored; **never print, copy into docs, commit, or disclose its values.** Use secret-manager/environment injection for any non-local deployment.

Important settings (names and safe defaults only):

| Variable | Purpose / default |
|---|---|
| `INSIGHTAI_DATA_DIR` | Dataset/version storage; `./data` |
| `INSIGHTAI_FRONTEND_DIR` | Built SPA directory for single-container serving; `/app/frontend/dist` in `Dockerfile.render` |
| `INSIGHTAI_MAX_UPLOAD_BYTES` | Upload cap; `20971520` |
| `INSIGHTAI_MAX_ROWS` / `INSIGHTAI_MAX_COLUMNS` | Dataset shape limits; 100000 / 200 |
| `INSIGHTAI_CORS_ORIGINS` | Allowed frontend origins; local Vite origin in `.env.example` |
| `VITE_API_URL` | Frontend API prefix; `/api/v1` |
| `INSIGHTAI_API_PROXY` | Vite proxy target; local backend on port 8001 |
| `DATABASE_URL` | Optional PostgreSQL metadata URL; unset/empty selects SQLite |
| `POSTGRES_PASSWORD` | Compose PostgreSQL password; replace the local-development fallback outside local use |
| `INSIGHTAI_RATE_LIMIT_REQUESTS` / `INSIGHTAI_AI_RATE_LIMIT_REQUESTS` | General/AI rate limits per client; 120 / 15 |
| `INSIGHTAI_RATE_LIMIT_WINDOW_SECONDS` | Rate-limit window; 60 |
| `INSIGHTAI_AUTH_RATE_LIMIT_REQUESTS` | Registration/login per-client limit; 10 per window |
| `INSIGHTAI_RATE_LIMIT_HASH_KEY` | Stable secret used to HMAC client addresses in shared rate-limit storage; required in production |
| `INSIGHTAI_TRUSTED_PROXY_CIDRS` | Comma-separated trusted ingress CIDRs; required in production, no wildcards |
| `INSIGHTAI_HISTORY_RETENTION_DAYS` | Analyst history retention; 0 disables cleanup |
| `INSIGHTAI_ENV`, `INSIGHTAI_COOKIE_SECURE` | Set `production` and `true` behind HTTPS; production startup rejects insecure auth cookies |
| `INSIGHTAI_LEGACY_OWNER_EMAIL` | Optional normalized email allowed to claim ownerless legacy datasets; unset means none |
| `LLM_PROVIDER`, `GEMMA_MODEL`, `GEMMA_API_KEY` | Provider selection, model ID, server-only credential |
| `LLM_TIMEOUT_SECONDS`, `LLM_MAX_RETRIES` | Provider timeout/retry settings; 60 / 1 in example |

The API key is only used server-side. The adapter limits timeouts/retries and avoids returning provider prompts/error bodies to the frontend. Restart the backend after environment changes.

## 8. Local setup and run

Prerequisites documented by the project: Python 3.11+, Node.js 20+, and npm. The current backend Docker image uses Python 3.13. Use separate terminals.

```bash
cp .env.example .env
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
cd frontend
npm ci
cd ..
```

Backend:

```bash
set -a
source .env
set +a
source .venv/bin/activate
cd backend
uvicorn app.main:app --reload --port 8001
```

Frontend, in a second terminal:

```bash
set -a
source .env
set +a
cd frontend
npm run dev -- --port 5174
```

Open `http://localhost:5174`; API docs are at `http://localhost:8001/docs`. The backend stores files and SQLite metadata beneath the configured data directory. Changing to PostgreSQL does not migrate existing SQLite metadata.

Useful checks:

```bash
./.venv/bin/python -m pytest -q
./.venv/bin/python -m pytest backend/tests/test_analyst_benchmark.py -v
./.venv/bin/python -m pytest backend/tests/test_business_insights_benchmark.py -v
cd frontend
npm test
npm run lint
npm run build
```

Run PostgreSQL integration tests only with a dedicated test database configured as `INSIGHTAI_TEST_DATABASE_URL`; do not point tests at a database containing data to retain.

## 9. Deployment configuration and status

`docker-compose.yml` runs:

- backend on container port 8000, health-checked at `/api/v1/health`;
- PostgreSQL 17 with a persistent `insightai-postgres` volume;
- frontend on host port 3000, served by Nginx and proxying `/api/`;
- `insightai-data` persistent volume for uploaded files/versions.

Build/start locally with `docker compose up --build`; open `http://localhost:3000`. `docker compose down` stops containers but leaves named volumes. Compose uses a local-development password fallback; set a strong secret externally for any shared environment. The Compose stack and PostgreSQL test were verified locally. No public deployment URL or verified live deployment is established.

[`render.yaml`](./render.yaml) is a prepared, unapplied Blueprint: one Docker web service serves the frontend/API at the same origin, uses managed private PostgreSQL, and mounts a 10 GB persistent `/data` disk. The configured web/database plans are paid; verify current pricing and review before applying. `Dockerfile.render` builds the frontend and runs Uvicorn as a non-root user. The image has passed a local build and production-configured smoke test. Render provider validation is still unverified because the CLI is unavailable. The workspace has no Git metadata, so a connected Git repository is a prerequisite to creating the Blueprint. Set `GEMMA_API_KEY` through Render's secret environment configuration only if live provider requests are wanted.

The smoke script checks frontend HTML, proxied/direct health, authentication, and applicable browser security headers without modifying data:

```bash
python scripts/deployment_smoke.py --base-url http://localhost:3000
```

## 10. Design decisions and dependencies

- Preserve original datasets; cleaning must be previewed, explicitly approved, auditable, and versioned.
- Keep calculation output independent from model prose. Evidence and numbers are computed/validated by the backend.
- Never execute model-generated code. SQL must pass parser/AST and active-dataset restrictions before DuckDB execution.
- Auto routing is deterministic for recognized questions, reducing unnecessary provider calls; ambiguous requests should fail/clarify rather than guess.
- Provider-dependent requests require explicit consent; deterministic profiling and insights remain available when the model is unavailable.
- Dataset access is authenticated and owner-scoped by middleware before dataset, session, history, deletion, or file handlers execute.
- PostgreSQL is optional for local operation but Compose config requires PostgreSQL. There is no automatic data migration between SQLite and PostgreSQL.
- Report-history metadata is client-local; Analyst session/history metadata is server-side.
- Authenticated API uses `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `GET /api/v1/auth/me`, and `POST /api/v1/auth/logout`. Non-public API paths require a valid session cookie; writes additionally require `X-CSRF-Token` matching the CSRF cookie. The browser uses credentials-included same-origin `/api/v1` calls.

## 11. Exact next steps for the next coding agent

1. Re-open `docs/implementation-plan.md`, `docs/prd.md`, `docs/trd.md`, and the relevant implementation/tests before editing; treat PDF-only requirements as unverified until a PDF reader is available.
2. Confirm the hosting platform's trusted ingress CIDRs; enter them into Render as `INSIGHTAI_TRUSTED_PROXY_CIDRS`. Do not deploy with a guessed CIDR or broad range. The Blueprint generates the stable HMAC key.
3. Confirm Render's current disk snapshot/PostgreSQL recovery eligibility and retention for the selected plans. Configure off-platform backups for both `/data` uploads and a PostgreSQL logical export; rehearse restore into isolated resources.
4. Configure a dedicated PostgreSQL test DB for repeatable CI; local Compose PostgreSQL integration has passed using a temporary schema.
5. Publish the code to a connected Git repository, confirm current Render pricing/region, validate the Blueprint in Render, and provision only after reviewing the paid resources.
6. Add Render secrets through its dashboard if needed, deploy, run `scripts/deployment_smoke.py`, then verify upload → clean/version → analyze → export, restart persistence, and backup/recovery. Record the URL and behavior only after verification.
7. Design a reviewed, privacy-safe live Gemma evaluation set. Measure tool choice, answer/evidence correctness, explanation quality, latency, timeout/error rates, and fallback behavior; do not represent provider wiring as live-verified until this is run.
8. Revisit optional work (background jobs, role-inference improvements, saved insight snapshots) based on measured need. Also review the frontend bundle-size warning and Starlette/httpx test deprecation during routine maintenance.

The authentication and ownership model is implemented and covered locally. Account-lifecycle extensions are intentionally outside current scope; do not claim production readiness until deployment hardening and a public deployment are validated.
