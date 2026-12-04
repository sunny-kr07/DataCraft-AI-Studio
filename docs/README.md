# DataCraft AI Studio — AI Data Analysis Copilot

DataCraft AI Studio is an end-to-end AI-powered analytics platform that ingests CSV/Excel files, profiles and cleans data, performs exploratory data analysis, answers natural-language questions, generates visualizations, and produces business reports.

## Product goals
- Turn raw tabular data into reliable, explainable analysis.
- Support two analysis engines: predefined Python tools and natural-language-to-SQL.
- Use Gemma 4 for planning, structured recommendations, SQL drafting, and explanations.
- Keep calculations deterministic and auditable; the LLM is not the source of truth for numbers.
- Deliver a polished workspace with a forest-green, emerald, sage, and pale-mint design system.

## Proposed stack
- Frontend: React + TypeScript + Tailwind CSS; shadcn/ui; Plotly
- Backend: FastAPI, Pydantic
- Data: Pandas, NumPy, DuckDB
- Model: Gemma 4 via a supported hosted API or a separately deployed inference endpoint
- Persistence: PostgreSQL for metadata and history; object/file storage for datasets
- Tests: Pytest and frontend tests
- Deployment: frontend host + API host + managed database/storage, subject to current free-tier limits

## Documentation
- `prd.md` — product requirements
- `trd.md` — technical requirements and architecture
- `app-flow.md` — user journeys and application flow
- `ui-ux-design.md` — design system and interaction rules
- `dashboard-layout.md` — page-by-page dashboard layout
- `backend-schema.md` — API contracts, data models, and persistence
- `implementation-plan.md` — phased build plan
- `overall-project.pdf` — printable project overview

## Model choice: Gemma 4
The project uses Gemma 4, with model ID configured through environment variables. For a hosted Google Gemini API integration, current official documentation lists `gemma-4-26b-a4b-it` and `gemma-4-31b-it`. Verify model availability, API limits, structured-output behavior, and tool-calling compatibility with the selected provider before implementation. Smaller Gemma 4 variants may require self-hosted inference or another compatible provider. Do not hard-code provider-specific assumptions throughout the application.

## Core architecture rule
Use Gemma 4 for intent interpretation, tool selection, cleaning suggestions, SQL drafting, and explanation. Use validated Python/SQL execution for actual calculations. Never trust model-generated numbers without computing them from the dataset.

## Security baseline
- Never commit API keys or real user datasets.
- Validate file type, file size, encoding, and parser errors.
- Treat file content, column names, and cell text as untrusted data, not system instructions.
- Restrict SQL to read-only operations against the active dataset.
- Enforce per-user dataset access, query timeouts, memory limits, and row limits.
- Keep original data immutable; log every transformation.
