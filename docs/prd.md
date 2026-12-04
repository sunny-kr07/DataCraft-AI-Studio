# Product Requirements Document (PRD)
## DataCraft AI Studio — AI Data Analysis Copilot

**Status:** Draft v1.0  
**Primary audience:** Portfolio reviewers, analysts, small-business users  
**Primary domain for MVP:** Retail sales analytics  
**Model family:** Gemma 4

## 1. Product vision
Make data analysis approachable by guiding a user from raw CSV/Excel files to data-quality improvements, exploratory analysis, evidence-backed answers, visualizations, and shareable reports.

## 2. Problem statement
Users often spend substantial time inspecting inconsistent spreadsheets, cleaning data, creating charts, and translating findings into business language. Users without strong SQL or Python skills may struggle to investigate their own data.

## 3. Goals
1. Load CSV and Excel datasets safely.
2. Profile schema, types, missingness, duplicates, and potential anomalies.
3. Recommend cleaning actions with transparent impact previews and user approval.
4. Generate descriptive statistics and appropriate charts.
5. Answer natural-language questions using two execution modes:
   - Tool-based Python analysis
   - Natural-language-to-SQL using DuckDB
6. Explain results with links to computed evidence.
7. Export cleaned data and a report.
8. Demonstrate evaluation, security, observability, and reproducibility.

## 4. Non-goals for MVP
- Arbitrary code execution from the LLM.
- Unrestricted SQL or database access.
- Guaranteed causal inference.
- Automated fraud or compliance decisions.
- Real-time multi-user collaborative editing.
- Training a foundation model from scratch.
- Supporting every file format and very large data warehouses at launch.

## 5. Target users
- Business analysts who need to explore spreadsheets quickly.
- Small-business operators who want basic sales insights.
- Students and early-career professionals learning analytics.
- Portfolio reviewers evaluating AI engineering skills.

## 6. Primary user journey
Upload a dataset → preview it → profile data quality → review cleaning proposals → approve selected transformations → explore charts and statistics → ask questions in AI Analyst → inspect calculation/SQL evidence → export cleaned CSV and PDF report.

## 7. Functional requirements
### FR-01 Upload and ingestion
- Accept `.csv` and `.xlsx` in MVP.
- Validate extension, MIME/content, size, and parsing.
- Display row/column counts and a sample preview.
- Preserve an immutable original file/version.

### FR-02 Profiling
- Infer column types and likely roles.
- Calculate missing count/percentage, distinct count, duplicate rows, summary statistics, and basic validity checks.
- Clearly label heuristics and possible issues.

### FR-03 Cleaning
- Suggest operations for missing values, exact duplicates, whitespace/casing normalization, date parsing, and type conversion.
- Preview affected rows and expected impact.
- Require approval for destructive or ambiguous changes.
- Log before/after metrics and allow reset to the original version.

### FR-04 EDA
- Provide descriptive statistics, distributions, category comparisons, trends, correlations, and potential outliers.
- Select chart types using deterministic rules.
- Support filters and chart/table export where feasible.

### FR-05 AI Analyst
- Accept natural-language questions.
- Offer `Auto`, `Tool-based`, and `SQL` modes.
- Use Gemma 4 to interpret intent and produce structured proposals.
- Execute calculations with deterministic tools or validated SQL.
- Return answer, result data, chart spec, method, warnings, and evidence.

### FR-06 Reports and export
- Download cleaned CSV.
- Generate PDF summary with dataset profile, cleaning log, charts, key findings, limitations, and recommendations.
- Optional Excel workbook with data, quality issues, and metrics.

### FR-07 History
- Record analysis sessions, dataset versions, operations, questions, execution mode, model metadata, and report metadata.
- Allow users to reopen previous sessions where retained.

### FR-08 Errors and accessibility
- Provide understandable error messages, loading states, empty states, keyboard navigation, visible focus, and accessible contrast.

## 8. Non-functional requirements
- Numerical answers must be computed by Python/SQL, not invented by the LLM.
- Use request timeouts and resource limits.
- Make core data transformations testable and reproducible.
- Do not log raw sensitive cell values by default.
- Keep secrets server-side.
- Make UI responsive for desktop and tablet; mobile support should preserve core workflows.
- Provide clear limitations when a question cannot be answered from the active dataset.

## 9. MVP acceptance criteria
- A valid CSV/XLSX can be uploaded and previewed.
- Profiling output matches unit-test fixtures.
- Cleaning actions are previewed, approved, logged, and reversible by restoring the original.
- Tool-based mode answers benchmark questions within defined numeric tolerances.
- SQL mode blocks write/DDL statements and only queries the active dataset.
- Results include method and evidence; failures do not fabricate answers.
- CSV and PDF exports work on the sample retail dataset.
- README documents setup, environment variables, limitations, tests, and deployment.

## 10. Success metrics
Track rather than assume:
- Benchmark answer accuracy
- Cleaning operation correctness
- Tool selection accuracy
- SQL validation/rejection correctness
- Successful upload rate
- Median analysis latency
- Error rate
- Cost per analysis session, if provider billing data is available
