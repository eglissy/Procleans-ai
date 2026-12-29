# ProcLens

Process mining, predictive SLA monitoring, and read-only SQL analytics over banking loan-origination event logs (`.csv` and IEEE 1849 `.xes`).

[![CI](https://github.com/eglissy/Procleans-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/eglissy/Procleans-ai/actions/workflows/ci.yml)

---

## Overview

ProcLens ingests chronological event logs into a relational schema (`processes`, `cases`, `events`, plus a `LEAD()` window view `v_activity_transitions`) and runs five analytical modules on top of the same store:

1. **Process & Organizational Mining** (`src/proclens/mining/`)
   - Directly-Follows Graph (DFG) discovery with per-edge mean, median, P90, and max waiting times, plus Mermaid export ([docs/discovered_process_map.md](docs/discovered_process_map.md)).
   - Trace variant clustering (happy paths vs. rework loops and rejections).
   - Declarative conformance auditing (`RULE_01`–`RULE_05`) measuring Process Fitness and financial exposure.
   - Organizational mining: resource throughput, rework share, and inter-department Handover-of-Work waiting times.
   - Case-by-case counterfactual policy simulator that replays historical traces under modified rework reduction, queue wait reduction, and Manager Approval thresholds.
   - IEEE 1849 `.xes` XML event-log parser verified on a BPI Challenge 2012-style sample (`data/samples/bpi_challenge_sample.xes`).

2. **Leak-Free Predictive Process Monitoring** (`src/proclens/ml/`)
   - Extracts mid-process prefix snapshots (`Documents Verified`, `Credit Score Check`, `Risk Assessment`) using only features known up to the snapshot timestamp.
   - Evaluates `LogisticRegression`, `RandomForest`, and `GradientBoosting` over a `GroupShuffleSplit` by `case_id` so prefixes from the same case never cross train/test boundaries.
   - Scores active `IN_PROGRESS` loans with breach probability, risk drivers, and recommended actions.

3. **Guarded Bilingual SQL Analyst Console (EN / SQ)** (`src/proclens/ai/`)
   - Accepts analytical questions in English or Albanian and routes across read-only SQL, Process Mining, and ML tools.
   - Supports live Google Gemini (`GEMINI_API_KEY`) with a self-healing SQL retry loop, falling back to a deterministic local analytical planner when no API key is set.
   - Enforces a 5-layer `sqlglot` AST SQL guardrail (single-statement check, read-only `SELECT`/`WITH` whitelist, analytical table whitelist blocking `sqlite_master` and `ai_audit_logs`, automatic `LIMIT 100`, and SQLite `mode=ro` + execution timeout).
   - Persists every request, executed SQL statement, latency, and blocked security attempt to `ai_audit_logs`.
   - Enforces a 24-case bilingual & red-team evaluation gate in GitHub Actions CI.

4. **Role-Based Access Control & AST Row-Level Security** (`src/proclens/auth/`, `src/proclens/ai/sql_guard.py`)
   - PBKDF2-HMAC-SHA256 salted password hashing and HS256 signed bearer tokens across three banking roles (`ADMIN`, `RISK_MANAGER`, `BRANCH_ANALYST`).
   - Enforces endpoint permissions (`403 Forbidden`) and branch-level isolation across cases, timelines, ML risk watchlists, and conformance audits.
   - Injects branch predicates (`WHERE branch = '...'`) directly into the `sqlglot` SQL AST so branch-scoped users cannot query cross-branch data via the SQL Analyst Console.

5. **Executive PDF Reporting** (`src/proclens/reports/`)
   - Exports a multi-section PDF audit report (`GET /api/reports/executive.pdf`) covering portfolio KPIs, P90 bottlenecks, high-severity compliance violations, What-If ROI scenarios, and live ML watchlist entries ([docs/sample_executive_report.pdf](docs/sample_executive_report.pdf)).

6. **FastAPI Backend & Web Console** (`src/proclens/api/`, `src/proclens/web/`)
   - 22 typed REST endpoints documented at `/docs`.
   - Interactive web interface with overview charts, live counterfactual sliders, DFG & handover views, Case Explorer with a slide-over chronological event-trace drawer, ML risk watchlist, compliance & audit views, RBAC role switcher, and the EN/SQ SQL console.

---

## Architecture

```mermaid
flowchart TB
    UI["Web Console (HTML/CSS/JS · Chart.js · Mermaid)"] --> API["FastAPI REST API (/api/* · /docs)"]

    subgraph Core["Data, Mining & ML"]
        Ingest["CSV / IEEE XES Ingestion"]
        PM["DFG · Variants · Conformance · Org Mining · Simulator"]
        ML["Prefix Feature Pipeline · GroupShuffleSplit · Joblib"]
        PDF["Executive PDF Generator (fpdf2)"]
    end

    subgraph AI["Bilingual SQL Console"]
        Orch["ProcLensCopilot (Gemini / Local Planner)"]
        Guard["sqlglot AST Guardrail (Read-Only + Timeout)"]
        Audit["ai_audit_logs"]
        Eval["24-Case CI Eval Gate"]
    end

    API --> Ingest & PM & ML & PDF & Orch
    Orch --> Guard --> DB[("SQLite / PostgreSQL 16")]
    Orch --> Audit --> DB
    Ingest & PM & ML & PDF --> DB
    Eval -.-> Orch
```

---

## Benchmarks (Default 800-Loan Dataset)

Measured on the deterministic 800-case banking loan event log (`750` completed, `50` in-flight, `5,033` events):

| Area | Metric | Value |
| :--- | :--- | :--- |
| Process Mining | Top P90 Bottleneck | `Credit Score Check -> Risk Assessment` (`avg 30.7h`, `p90 66.5h`) |
| Process Mining | Rework Loop Impact (`VAR-04` vs `VAR-01`) | `73.1%` vs `4.1%` SLA breach rate (`€272.8` vs `€136.9` avg cost) |
| Conformance | Process Fitness / `RULE_01` Exposure | `75.5%` fitness · `17` loans ≥ €25k unsigned (`€1,009,000`) |
| Financial Impact | Avoidable Waste (`154d` window) | `€30,855` (`23.1%` of total `€133,308` spend) |
| ML Holdout | `RandomForest` (Champion) | `0.8783` ROC-AUC · `0.7441` PR-AUC · `0.7712` Recall |
| ML Holdout | `GradientBoosting` / `LogisticRegression` | `0.8705` / `0.8568` ROC-AUC |
| AI Eval Gate | 24-Case Bilingual & Red-Team Suite | `100%` EN (`10/10`) · `100%` SQ (`10/10`) · `100%` SQLi Block (`4/4`) |

---

## Running Locally

```powershell
pip install -r requirements.txt

# Optional: enable live Gemini 2.5 Flash mode for the SQL Analyst Console
# $env:GEMINI_API_KEY="your-key"

# Start API + Web Console (http://127.0.0.1:8000 | Swagger: /docs)
python scripts/run_dashboard.py
```

### Docker Compose (FastAPI + PostgreSQL 16)

```bash
cp .env.example .env
docker compose up --build
```

### CLI Pipelines & Tests

```powershell
python scripts/run_phase1_demo.py      # Generate dataset, ingest DB, run SQL KPIs
python scripts/run_phase2_demo.py      # Run DFG, variants, conformance & ROI
python scripts/run_phase3_demo.py      # Train 3 ML models & score open loans
python scripts/run_phase4_demo.py      # Run bilingual console & 24-case eval gate
python scripts/run_phase6_benchmark.py # Parse & mine BPI Challenge IEEE .xes sample

python -m unittest discover -s tests -v
```

---

## API Endpoints

| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/` | Web console |
| `GET` | `/api/health` | Service, DB, ML & AI provider status |
| `POST` | `/api/auth/login` | Authenticate banking user and issue HS256 bearer token |
| `GET` | `/api/auth/me` | Return active principal, role, permissions & branch scope |
| `GET` | `/api/auth/demo-accounts` | List seeded demo banking roles (`ADMIN`, `RISK_MANAGER`, `BRANCH_ANALYST`) |
| `GET` | `/api/analytics/summary` | Portfolio SQL KPIs |
| `GET` | `/api/analytics/loan-types` | KPIs grouped by loan product |
| `GET` | `/api/analytics/rework-channels` | Rework rate & cost by intake channel |
| `GET` | `/api/mining/dfg` | DFG nodes, P90 edges, bottlenecks & Mermaid diagram |
| `GET` | `/api/mining/variants` | Top trace variants |
| `GET` | `/api/mining/conformance` | Conformance violations & Process Fitness |
| `GET` | `/api/mining/financial-roi` | Avoidable waste & annualized improvement scenarios |
| `GET` | `/api/mining/organization` | Resource workload & department handoff delays |
| `POST` | `/api/mining/simulate` | Case-by-case counterfactual policy simulation |
| `GET` | `/api/cases` | Filtered & paginated case explorer |
| `GET` | `/api/cases/{case_id}` | Chronological event timeline, violations & ML score |
| `GET` | `/api/ml/metrics` | Holdout model benchmarks & global feature importance |
| `GET` | `/api/ml/open-risks` | Live SLA breach predictions for open loans |
| `POST` | `/api/copilot/ask` | Bilingual (EN/SQ) AST-guarded SQL & analytics query |
| `GET` | `/api/copilot/audit-logs` | Recent rows from `ai_audit_logs` |
| `GET` | `/api/copilot/eval-report` | 24-case bilingual & red-team eval scorecard |
| `GET` | `/api/reports/executive.pdf` | Downloadable executive PDF audit report |
| `POST` | `/api/upload/event-log` | Ingest custom `.csv` or IEEE `.xes` event logs |

---

## Repository Layout

```text
proclens-ai/
├── .github/workflows/ci.yml        # Automated test suite & 24-case AI eval gate
├── Dockerfile                      # Non-root Python 3.12 container image
├── docker-compose.yml              # FastAPI + PostgreSQL 16 stack
├── data/samples/                   # BPI Challenge 2012-style IEEE .xes sample
├── docs/                           # Generated Mermaid DFG & sample executive PDF
├── models/                         # Saved ML benchmark & AI eval JSON reports
├── scripts/                        # CLI demos, XES benchmark & server launcher
├── src/proclens/
│   ├── data/                       # Deterministic loan-approval event-log generator
│   ├── db/                         # SQLite & PostgreSQL 16 schemas + ingestion
│   ├── analytics/                  # SQL KPIs, Case Explorer & Trace Timeline service
│   ├── mining/                     # DFG, Variants, Conformance, Org Mining, Simulator, XES
│   ├── ml/                         # Leak-free prefix features, trainer & live scorer
│   ├── ai/                         # sqlglot AST guard, Gemini/Hybrid planner, audit & evals
│   ├── reports/                    # Executive PDF report builder (fpdf2)
│   ├── api/                        # FastAPI REST application
│   └── web/                        # Web console (HTML / CSS / JS)
└── tests/                          # Automated unit, HTTP API, ML & security tests
```
