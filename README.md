<p align="center">
  <img src="frontend/public/datacraft-ai-studio-logo.png" alt="DataCraft AI Studio Logo" width="150" />
</p>

<h1 align="center">DataCraft AI Studio</h1>

<p align="center">
  An AI-powered data analysis platform that transforms raw datasets
  into clean, insightful, and actionable reports.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3776AB?style=flat&logo=python&logoColor=white" />
  <img src="https://img.shields.io/badge/FastAPI-009688?style=flat&logo=fastapi&logoColor=white" />
  <img src="https://img.shields.io/badge/React-61DAFB?style=flat&logo=react&logoColor=black" />
</p>

<p align="center">
  <a href="https://data-craft-ai-studio.vercel.app">Live Demo</a>
</p>

DataCraft AI Studio helps users move from raw tabular data to a structured analysis workflow. Upload a dataset, inspect its quality, review suggested cleaning operations, explore statistics and visualizations, ask analytical questions, and export reports—all from one workspace.

> **Demo deployment:** The frontend is hosted on Vercel and the FastAPI backend is hosted on Render. The current demo uses Render's free instance and temporary local storage. Uploaded files and SQLite-backed application data can be lost when the backend restarts, redeploys, or spins down. Do not use the demo for important or sensitive data.

---

## Live application

- **Frontend:** https://data-craft-ai-studio.vercel.app
- **Backend:** https://datacraft-ai-studio.onrender.com
- **Health check:** https://datacraft-ai-studio.onrender.com/api/v1/health

The API's interactive documentation (`/docs`) is protected by the application's authentication middleware in the current configuration. The public health endpoint is the recommended deployment check.

---

## Features

### Dataset ingestion and profiling
- Upload CSV and Excel (`.xlsx`) datasets.
- Validate file structure and enforce upload, row, and column limits.
- Preview and search dataset rows.
- Infer column types and roles.
- Inspect missing values, duplicate rows, distinct values, and numerical summaries.

### Data cleaning
- Generate cleaning proposals for missing values, whitespace, and exact duplicates.
- Preview the impact before applying changes.
- Explicitly approve or reject proposed operations.
- Preserve the original upload and create versioned cleaned datasets.
- Review cleaning history and restore the original as a new version.

### Exploratory data analysis
- View descriptive statistics, data-quality scores, and correlations.
- Generate schema-aware bar, line, scatter, and histogram charts.
- Filter charts by exact categorical values.
- Review IQR-based anomaly candidates.
- Export chart data to CSV.

### Business insights
- Calculate supported KPIs, trends, segment comparisons, and data-quality findings.
- Display supporting metrics and evidence for calculated findings.
- Request optional AI explanations and follow-up guidance with explicit consent.

### AI Analyst
- Ask natural-language questions about the active dataset.
- Choose Auto, Tool-based, or SQL analysis modes.
- Use deterministic Python tools or validated, read-only DuckDB SQL for calculations.
- Review generated SQL and supporting evidence.
- Save and reopen dataset-scoped Analyst sessions and opted-in analysis history.

### Reports and exports
- Download the original uploaded dataset.
- Export the active dataset version as spreadsheet-safe CSV.
- Generate PDF reports containing dataset quality, schema, statistics, correlations, and computed business insights.

### Accounts and security
- Register, sign in, and sign out.
- Use server-managed sessions in HttpOnly cookies.
- Protect state-changing requests with CSRF validation.
- Keep datasets isolated by authenticated account.
- Apply configurable rate limits to general, AI, and authentication requests.

---

## How it works

```text
React + TypeScript frontend
          |
          | /api/v1 requests
          v
       FastAPI
          |
          +----------------------+
          |                      |
          v                      v
   Pandas / NumPy          DuckDB + SQLGlot
   profiling, cleaning     validated read-only SQL
   and calculations       over the active dataset
          |                      |
          +----------+-----------+
                     |
                     v
          Structured results + evidence
                     |
                     v
       Optional Gemini / Gemma explanation
       (only after explicit user consent)
```

**Core design principle:** AI can help interpret questions, plan supported analysis, and explain calculated findings. It is not treated as the source of truth for numerical results. Python/Pandas or validated DuckDB SQL performs the calculations. Model-generated Python or shell commands are not executed.

Raw dataset rows are not automatically sent to the AI provider. Provider requests are consent-gated and use bounded question/schema/context or computed aggregate findings as appropriate.

---

## Technology stack

| Layer | Technologies |
|---|---|
| Frontend | React, TypeScript, Vite |
| Styling and UI | Tailwind CSS 4, custom component system, Lucide |
| Visualization | Plotly |
| Frontend tests | Vitest, Testing Library, jsdom |
| Backend API | Python, FastAPI, Pydantic, Uvicorn |
| Data processing | Pandas, NumPy |
| Analytical SQL | DuckDB, SQLGlot |
| Metadata storage | SQLite by default; PostgreSQL supported through `DATABASE_URL` |
| File ingestion | Pandas, openpyxl |
| Reports | ReportLab |
| AI integration | Google Gemini `generateContent` API with a configurable Gemma model |
| Deployment | Vercel (frontend), Render (backend) |

---

## Application screens

The workspace includes:

- Overview
- Data preview
- Data quality
- Explore
- AI insights
- AI Analyst
- Analysis history
- Report history
- Cleaning history

---

## Getting started locally

### Prerequisites

- Python 3.11 or newer
- Node.js 20 or newer
- npm

### 1. Clone the repository

```bash
git clone https://github.com/YOUR-USERNAME/YOUR-REPOSITORY.git
cd YOUR-REPOSITORY
```

### 2. Configure backend environment

Create a local environment file from the example:

```bash
cp .env.example .env
```

Set the values you need in `.env`. At minimum, configure a server-side Gemini API key if you want provider-powered explanations and Analyst planning:

```env
LLM_PROVIDER=google_genai
GEMMA_MODEL=gemma-4-26b-a4b-it
GEMMA_API_KEY=your_gemini_api_key
```

Keep `.env` private. Never commit API keys or other secrets.

### 3. Install backend dependencies

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
```

### 4. Install frontend dependencies

```bash
cd frontend
npm ci
cd ..
```

### 5. Run the backend

In a terminal from the repository root:

```bash
set -a
source .env
set +a

source .venv/bin/activate
cd backend
uvicorn app.main:app --reload --port 8001 --no-proxy-headers
```

The API runs at `http://localhost:8001`.

### 6. Run the frontend

In a second terminal from the repository root:

```bash
set -a
source .env
set +a

cd frontend
npm run dev -- --port 5174
```

Open **http://localhost:5174**.

The Vite development proxy forwards `/api` requests to the backend at `http://localhost:8001` by default. Set `INSIGHTAI_API_PROXY` if your local backend uses a different address.

### Local data

By default, uploaded files and SQLite metadata are stored under the repository's `data/` directory. This directory is ignored by Git.

- `INSIGHTAI_DATA_DIR` controls uploaded-file and version storage.
- An empty `DATABASE_URL` uses SQLite for metadata.
- Setting `DATABASE_URL` switches metadata persistence to PostgreSQL; it does not automatically migrate existing SQLite records.

---

## Environment variables

The repository includes `.env.example` with the full set of configurable variables. Common settings include:

| Variable | Purpose |
|---|---|
| `INSIGHTAI_ENV` | Application environment (`development` or `production`) |
| `INSIGHTAI_DATA_DIR` | Directory used for uploaded files and dataset versions |
| `INSIGHTAI_CORS_ORIGINS` | Comma-separated allowed browser origins |
| `INSIGHTAI_COOKIE_SECURE` | Marks authentication cookies as HTTPS-only |
| `INSIGHTAI_RATE_LIMIT_HASH_KEY` | Secret used to HMAC client identifiers for rate limiting |
| `INSIGHTAI_TRUSTED_PROXY_CIDRS` | Exact trusted proxy ingress CIDR ranges; required in production |
| `INSIGHTAI_MAX_UPLOAD_BYTES` | Maximum upload size in bytes |
| `INSIGHTAI_MAX_ROWS` | Maximum accepted dataset rows |
| `INSIGHTAI_MAX_COLUMNS` | Maximum accepted dataset columns |
| `INSIGHTAI_HISTORY_RETENTION_DAYS` | Retention for saved Analyst history; `0` retains history |
| `DATABASE_URL` | Optional PostgreSQL metadata database connection |
| `LLM_PROVIDER` | AI provider adapter (`google_genai`) |
| `GEMMA_MODEL` | Configured Gemma model identifier |
| `GEMMA_API_KEY` | Server-side provider API key |
| `LLM_TIMEOUT_SECONDS` | Provider request timeout |
| `LLM_MAX_RETRIES` | Provider retry limit |
| `VITE_API_URL` | Frontend API base path; defaults to `/api/v1` |

Do not expose `GEMMA_API_KEY`, database credentials, or rate-limit secrets as `VITE_*` variables. Vite variables are bundled into client-side code.

---

## Deployment

### Current demo architecture

```text
GitHub repository
      |
      +--------------------+
      |                    |
      v                    v
    Vercel               Render
  React frontend       FastAPI backend
      |                    |
      +---- /api proxy ----+
```

- **Frontend:** https://data-craft-ai-studio.vercel.app
- **Backend:** Render Web Service
- **API routing:** The frontend uses `/api/v1`; Vercel rewrites `/api/:path*` to the Render backend.
- **CORS:** Configure `INSIGHTAI_CORS_ORIGINS` on Render to include the exact Vercel origin: `https://data-craft-ai-studio.vercel.app`.

### Vercel frontend setup

Import the GitHub repository into Vercel and configure:

| Setting | Value |
|---|---|
| Framework preset | Vite |
| Root directory | `frontend` |
| Build command | `npm run build` |
| Output directory | `dist` |
| Install command | `npm install` |

Create `frontend/vercel.json` and replace the destination hostname with your Render service hostname:

```json
{
  "$schema": "https://openapi.vercel.sh/vercel.json",
  "rewrites": [
    {
      "source": "/api/:path*",
      "destination": "https://YOUR-RENDER-SERVICE.onrender.com/api/:path*"
    },
    {
      "source": "/(.*)",
      "destination": "/index.html"
    }
  ]
}
```

The frontend API client defaults to `/api/v1`, so `VITE_API_URL` can remain unset for this deployment.

### Render backend setup

Create a Render Web Service connected to the same GitHub repository:

| Setting | Value |
|---|---|
| Root directory | `backend` |
| Runtime | Python |
| Build command | `pip install -r requirements.txt` |
| Start command | `uvicorn app.main:app --host 0.0.0.0 --port $PORT --no-proxy-headers` |
| Instance | Free (for the demo) |

Configure the required application environment variables in the Render dashboard. Add `GEMMA_API_KEY` as a secret if provider-powered features are enabled. Set `INSIGHTAI_CORS_ORIGINS` to the exact Vercel origin.

### Free-tier storage limitation

The current demo intentionally uses temporary Render filesystem storage and local SQLite metadata, with no persistent disk. Render free instances have an ephemeral filesystem and can spin down after inactivity. Consequently:

- Uploaded datasets and generated files are temporary.
- SQLite user accounts, sessions, dataset metadata, and history are also temporary.
- Files and records can disappear after a restart, redeploy, or spin-down.
- A sleeping free instance may take time to respond to the first request.

This setup is suitable for a quick portfolio demonstration with disposable test data, not for durable multi-user use. For persistent deployment, move metadata to managed PostgreSQL and uploaded files to durable object storage or a persistent disk.

### Production security note

The current demo configuration was adjusted to get the free Render instance running while the trusted-proxy ingress configuration is unresolved. Treat the deployment as a **demonstration environment**, not a production-hardened service.

Before using production mode:

1. Set `INSIGHTAI_ENV=production`.
2. Keep `INSIGHTAI_COOKIE_SECURE=true` behind HTTPS.
3. Configure a strong, stable `INSIGHTAI_RATE_LIMIT_HASH_KEY`.
4. Set `INSIGHTAI_TRUSTED_PROXY_CIDRS` to the exact verified ingress CIDRs for the trusted proxy in front of the app. Do not guess these ranges and never trust `0.0.0.0/0` or `*`.
5. Review account lifecycle controls, backups, retention, and data protection.
6. Use durable storage for database metadata and uploaded datasets.

The application intentionally refuses production startup when required security settings are missing.

---

## API overview

All API routes are prefixed with `/api/v1`.

| Area | Example endpoints |
|---|---|
| Health | `GET /health` |
| Authentication | `POST /auth/register`, `POST /auth/login`, `GET /auth/me`, `POST /auth/logout` |
| Datasets | `POST /datasets`, `GET /datasets`, `GET /datasets/{dataset_id}` |
| Preview and profile | `GET /datasets/{dataset_id}/preview`, `GET /datasets/{dataset_id}/profile` |
| Analytics | `GET /datasets/{dataset_id}/analytics`, `POST /datasets/{dataset_id}/charts`, `POST /datasets/{dataset_id}/anomalies` |
| Cleaning | `POST /datasets/{dataset_id}/cleaning/proposals`, `POST /datasets/{dataset_id}/cleaning/apply` |
| Business insights | `GET /datasets/{dataset_id}/business-insights` |
| AI Analyst | `POST /datasets/{dataset_id}/analyst` |
| Exports | `GET /datasets/{dataset_id}/export.csv`, `GET /datasets/{dataset_id}/report.pdf` |
| Versions | `GET /datasets/{dataset_id}/versions`, `POST /datasets/{dataset_id}/restore-original` |

Most endpoints require an authenticated session. Mutating requests also require the CSRF token; the frontend API client attaches it automatically.

The health endpoint is public. API documentation may be protected by the authentication middleware in the deployed configuration.

---

## Testing and quality checks

### Backend tests

```bash
cd backend
python -m pytest
```

Optional benchmark tests:

```bash
python -m pytest tests/test_business_insights_benchmark.py -v
python -m pytest tests/test_analyst_benchmark.py -v
```

PostgreSQL integration tests require a dedicated test database:

```bash
INSIGHTAI_TEST_DATABASE_URL='postgresql://user:password@localhost:5432/insightai_test' \
python -m pytest tests/test_postgres_integration.py
```

### Frontend tests and build

```bash
cd frontend
npm test
npm run lint
npm run build
```

### Deployment smoke test

From the repository root:

```bash
python scripts/deployment_smoke.py --base-url https://data-craft-ai-studio.vercel.app
```

The smoke test checks the application shell, frontend-to-API health proxy, authentication requirement for dataset listing, and applicable security headers. It does not create, modify, or delete datasets.

---

## Project structure

```text
.
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── schemas.py
│   │   ├── storage.py
│   │   ├── profiling.py
│   │   ├── cleaning.py
│   │   ├── analytics.py
│   │   ├── business_insights.py
│   │   ├── analyst.py
│   │   ├── sql_analysis.py
│   │   ├── llm_provider.py
│   │   ├── csv_export.py
│   │   └── reports.py
│   ├── tests/
│   └── requirements.txt
├── frontend/
│   ├── src/
│   ├── public/
│   ├── package.json
│   ├── package-lock.json
│   └── vite.config.ts
├── docs/
├── scripts/
├── .env.example
├── Dockerfile.render
├── docker-compose.yml
├── pytest.ini
└── README.md
```

---

## Design and analytical safeguards

- Original uploaded datasets are preserved; cleaning operations create versioned copies.
- Cleaning changes require explicit approval.
- Dataset file names and storage paths are generated by the server.
- SQL analysis is restricted to validated, read-only queries against the active dataset.
- DuckDB query execution is bounded by timeout, memory, and result-row limits.
- AI-generated code is not executed.
- Numerical metrics and chart data are computed by Python/Pandas or validated SQL—not invented by the language model.
- AI explanations are advisory and require explicit user consent.
- Dataset access is scoped to the authenticated owner.
- Error responses include request IDs to help trace issues without exposing internal exception details.

---

## Documentation

Additional project documentation is available in [`docs/`](docs/):

- Product requirements: [`docs/prd.md`](docs/prd.md)
- Technical requirements: [`docs/trd.md`](docs/trd.md)
- Application flow: [`docs/app-flow.md`](docs/app-flow.md)
- UI/UX design: [`docs/ui-ux-design.md`](docs/ui-ux-design.md)
- Dashboard layout: [`docs/dashboard-layout.md`](docs/dashboard-layout.md)
- Backend schema: [`docs/backend-schema.md`](docs/backend-schema.md)
- Implementation plan: [`docs/implementation-plan.md`](docs/implementation-plan.md)
- Gemma integration: [`docs/gemma-4-integration.md`](docs/gemma-4-integration.md)

---

## Known limitations

- The free Render demo uses ephemeral local storage; data persistence is not guaranteed.
- Free hosting services may sleep or pause after inactivity.
- Account email verification, password reset, MFA, and external identity-provider login are not implemented.
- Live AI provider availability, rate limits, and model behavior depend on the configured Gemini API account and model availability.
- The current demo has not been hardened for sensitive or production workloads.

---

## License

## License

This project is licensed under the MIT License.
See the [LICENSE](LICENSE) file for details.
