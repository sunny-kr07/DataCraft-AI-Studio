# Backend Schema and API Contracts
## DataCraft AI Studio

This document defines a proposed MVP contract. Exact implementation can evolve, but keep response shapes stable between frontend and backend.

## 1. Core entities

### Dataset
- `id`: UUID
- `owner_id`: UUID/string (nullable in single-user prototype; required for multi-user)
- `name`: string
- `original_filename`: string
- `file_type`: `csv | xlsx`
- `storage_key`: server-managed opaque path/key
- `size_bytes`: integer
- `row_count`: integer
- `column_count`: integer
- `schema_json`: JSON
- `original_fingerprint`: string
- `active_version_id`: UUID
- `created_at`, `updated_at`: timestamp
- `status`: `uploaded | profiling | ready | failed`

### DatasetVersion
- `id`: UUID
- `dataset_id`: UUID
- `version_number`: integer
- `storage_key`: string
- `parent_version_id`: UUID nullable
- `change_summary`: JSON
- `created_at`: timestamp

### AnalysisSession
- `id`: UUID
- `dataset_id`: UUID
- `owner_id`: UUID/string
- `title`: string
- `created_at`, `updated_at`: timestamp
- `settings_json`: JSON

### ChatTurn
- `id`: UUID
- `session_id`: UUID
- `role`: `user | assistant | tool`
- `content`: text/JSON
- `execution_mode`: `auto | tool | sql | null`
- `status`: `pending | succeeded | failed`
- `created_at`: timestamp

### CleaningOperation
- `id`: UUID
- `dataset_version_id`: UUID
- `column_name`: string nullable
- `operation_type`: enum/string allowlist
- `parameters_json`: JSON
- `status`: `proposed | approved | rejected | applied | failed`
- `rows_affected`: integer nullable
- `cells_affected`: integer nullable
- `before_metrics_json`, `after_metrics_json`: JSON
- `created_by`: user/system
- `created_at`, `applied_at`: timestamps

### AnalysisRun
- `id`: UUID
- `session_id`: UUID
- `question`: text
- `execution_mode_requested`: `auto | tool | sql`
- `execution_mode_used`: `tool | sql`
- `model_id`: string
- `tool_name`: string nullable
- `sql_text`: text nullable
- `result_json`: JSON
- `evidence_json`: JSON
- `warnings_json`: JSON
- `status`: `queued | running | succeeded | failed`
- `duration_ms`: integer nullable
- `created_at`, `completed_at`: timestamps

### Report
- `id`: UUID
- `dataset_id`: UUID
- `session_id`: UUID nullable
- `format`: `pdf | xlsx | csv`
- `storage_key`: string
- `status`: `queued | ready | failed`
- `created_at`: timestamp

## 2. API endpoints
Prefix: `/api/v1`

### Health
- `GET /health` → `{ "status": "ok", "version": "..." }`

### Datasets
- `POST /datasets` multipart upload → dataset metadata
- `GET /datasets` → user's datasets
- `GET /datasets/{dataset_id}` → dataset metadata/schema
- `GET /datasets/{dataset_id}/preview?limit=100&offset=0`
- `GET /datasets/{dataset_id}/profile`
- `GET /datasets/{dataset_id}/versions`
- `POST /datasets/{dataset_id}/restore-original`

### Cleaning
- `POST /datasets/{dataset_id}/cleaning/proposals`
- `POST /datasets/{dataset_id}/cleaning/preview`
- `POST /datasets/{dataset_id}/cleaning/operations/{operation_id}/approve`
- `POST /datasets/{dataset_id}/cleaning/operations/{operation_id}/reject`
- `POST /datasets/{dataset_id}/cleaning/apply`
- `GET /datasets/{dataset_id}/cleaning/log`

### Analytics
- `POST /datasets/{dataset_id}/analytics/summary`
- `POST /datasets/{dataset_id}/analytics/chart`
- `POST /datasets/{dataset_id}/analytics/anomalies`

### AI Analyst
- `POST /datasets/{dataset_id}/sessions`
- `GET /sessions/{session_id}`
- `POST /sessions/{session_id}/messages`
- `GET /sessions/{session_id}/runs/{run_id}`
- `GET /sessions/{session_id}/runs/{run_id}/details`

Message request:
```json
{
  "question": "Compare revenue by region",
  "mode": "auto"
}
```

Analysis response:
```json
{
  "run_id": "uuid",
  "status": "succeeded",
  "mode_requested": "auto",
  "mode_used": "sql",
  "answer": "The West region has the highest revenue in this dataset.",
  "result": {
    "columns": ["region", "total_revenue"],
    "rows": []
  },
  "chart": {
    "type": "bar",
    "x": "region",
    "y": "total_revenue"
  },
  "evidence": {
    "calculation": "SUM(revenue) grouped by region",
    "filters": [],
    "row_count": 4
  },
  "warnings": [],
  "duration_ms": 420
}
```
Example rows and timings are illustrative.

### Reports
- `POST /datasets/{dataset_id}/reports` body includes format and selected sections
- `GET /reports/{report_id}`
- `GET /reports/{report_id}/download`

## 3. Error envelope
Every API response includes an `X-Request-ID` header. Error responses include the
same generated ID in the body so operators can correlate a client report with
server logs. Unexpected server errors use a generic message and do not expose
exception details.

```json
{
  "error": {
    "code": "UNSAFE_QUERY",
    "message": "This query is not permitted.",
    "request_id": "generated-uuid"
  }
}
```

## 4. Validation contracts
- Pydantic models for every request and structured LLM output.
- Strict enums for modes and operations.
- Maximum upload size, row/column limits, query duration, and result rows configured centrally.
- Return clear 4xx errors for invalid input; avoid leaking stack traces.
- Authorize dataset/session ownership on every endpoint.

## 5. SQL policy
- One read-only statement.
- Only the active dataset/table or explicitly registered tables.
- No DDL/DML, external file reads, network access, extension loading, or multiple statements.
- Parser/AST-based validation plus isolated execution and resource limits.
- Log query metadata; avoid logging raw dataset contents.

## 6. Notes
- JSON columns are appropriate for variable profiling details and result metadata; core relationships remain relational.
- Do not store API keys in database rows.
- Keep files in managed storage and use opaque storage keys.
- Add Alembic migrations as models evolve.
