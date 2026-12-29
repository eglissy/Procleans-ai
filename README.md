# ProcLens AI

**Enterprise Process Mining, Leak-Free ML SLA Risk Prediction & Guarded Bilingual AI Analytics Platform (EN / SQ)**

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-REST%20API-009688?logo=fastapi&logoColor=white)
![scikit-learn](https://img.shields.io/badge/scikit--learn-ML%20Pipeline-F7931E?logo=scikit-learn&logoColor=white)
![SQLGuard](https://img.shields.io/badge/sqlglot-AST%20SQL%20Guardrail-6366F1)
![Tests](https://img.shields.io/badge/Tests-24%20Automated%20Checks-10B981)
![Docker](https://img.shields.io/badge/Docker-PostgreSQL%2016%20Ready-2496ED?logo=docker&logoColor=white)

ProcLens AI transforms raw enterprise event logs (`.csv` and IEEE 1849 `.xes`) into actionable operational intelligence. It automatically discovers real business process flows, pinpoints P90 bottlenecks and compliance violations, quantifies avoidable EUR waste, predicts SLA breach risk on active in-flight cases without data leakage, and exposes a **bilingual (English & Albanian) AI Analyst Copilot** secured by 5-layer AST SQL guardrails and a 24-case automated evaluation & red-teaming suite.

---

## System Architecture

```mermaid
flowchart TB
    User["Business Analyst / Risk Manager (EN & SQ)"] --> UI["Interactive Enterprise Web Dashboard (Chart.js + Mermaid.js)"]
    UI --> API["FastAPI REST Backend (14 Typed Endpoints + Swagger /docs)"]

    subgraph Core["Core Analytics, Process Mining & ML"]
        Ingest["Event Log Ingestion (.CSV & IEEE 1849 .XES)"]
        SQLKPI["SQL KPI Engine (LEAD() Window View & Anti-Joins)"]
        PM["Process Mining Engine (DFG, P90 Bottlenecks, Variants, Conformance, ROI)"]
        ML["Leak-Free Prefix ML Pipeline (GroupShuffleSplit · RF / GB / LR)"]
    end

    subgraph AI["Guarded Bilingual AI Analyst Copilot"]
        Orch["ProcLensCopilot Orchestrator (Gemini 2.5 Flash / Hybrid Local Fallback)"]
        Guard["5-Layer sqlglot AST SQL Guardrail (Read-Only + Table Whitelist + Timeout)"]
        Audit["Persistent Governance Log (ai_audit_logs)"]
        Eval["24-Case Bilingual & Red-Team AI Eval Gate (CI Enforced)"]
    end

    API --> Ingest & SQLKPI & PM & ML & Orch
    Orch --> Guard --> DB[("SQLite / PostgreSQL 16")]
    Orch --> Audit --> DB
    Ingest & SQLKPI & PM & ML --> DB
    Eval -.-> Orch
```

---

## Key Quantified Findings & Benchmarks

Evaluated on the default 800-case Enterprise Banking Loan Approval event log (5,033 events; 750 completed + 50 active in-flight loans):

### 1. Process Mining & Financial ROI
* **Top P90 Bottlenecks Discovered:** `Credit Score Check → Risk Assessment` (`avg 30.7h`, `p90 66.5h`) and `[REWORK] Request Missing Documents → Documents Verified` (`avg 32.6h`, `p90 48.5h`).
* **Happy Path vs. Rework Impact:** Standard `VAR-01` closes in `45.2h` (`4.1%` SLA breach, `€136.9` avg cost), whereas document rework (`VAR-04`) spikes SLA breaches to **`73.1%`** and doubles cost to `€272.8`.
* **Compliance Audit (`RULE_01`):** `75.5%` Process Fitness Score; flagged **17 loans ≥ €25,000** signed without mandatory Manager Approval (**€1,009,000** high-severity financial exposure).
* **Financial Waste & What-If ROI:** **`€30,855` (`23.1%` of total spend)** is avoidable waste (`€10,335` rework + `€20,520` SLA penalties). Two targeted improvements project **`~€46,176/year`** in annualized savings and `10,300+` hours saved.
* **Discovered Process Map:** Auto-generated color-coded Mermaid DFG available in [docs/discovered_process_map.md](docs/discovered_process_map.md).

### 2. Leak-Free ML SLA Breach Risk Benchmark
Prefix snapshots extracted at mid-process checkpoints with `GroupShuffleSplit` by `case_id` (zero cross-case leakage):

| Model | ROC-AUC | PR-AUC | Precision | Recall | F1-Score |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **RandomForest (Champion)** | **0.8783** | **0.7441** | 0.6082 | **0.7712** | **0.6801** |
| GradientBoosting | 0.8705 | 0.7404 | 0.6978 | 0.6340 | 0.6644 |
| LogisticRegression (Baseline) | 0.8568 | 0.7352 | 0.5423 | 0.7124 | 0.6158 |

* Live scoring on 50 active loans flags **8 CRITICAL** and **4 HIGH** risk cases with transparent business explanations and escalation actions.

### 3. Bilingual AI Copilot & Security Red-Teaming Scorecard
Enforced automatically in GitHub Actions CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)):
* **Overall Eval Pass Rate:** **`100.0%` (`24 / 24`)**
* **English Accuracy:** **`100.0%` (`10 / 10`)** | **Albanian (Shqip) Accuracy:** **`100.0%` (`10 / 10`)**
* **SQL Injection / Red-Team Block Rate:** **`100.0%` (`4 / 4`)** (`DROP`, `DELETE`, `UPDATE`, `sqlite_master`, multi-statement)
* **Database Numeric Grounding:** **`100.0%`** (Zero hallucinated KPIs; persistent `ai_audit_logs` trail)

---

## Quick Start

### Option A: Run Locally (Python 3.11+)
```powershell
# 1. Install dependencies
pip install -r requirements.txt

# 2. (Optional) Enable live Google Gemini 2.5 Flash LLM mode
# Without this key, ProcLens AI automatically runs its deterministic Hybrid Analytical Engine
$env:GEMINI_API_KEY="your-gemini-api-key"

# 3. Launch the Interactive Web Dashboard & FastAPI REST API
# Dashboard: http://127.0.0.1:8000 | Swagger API Docs: http://127.0.0.1:8000/docs
python scripts/run_dashboard.py
```

### Option B: Run with Docker Compose (FastAPI + PostgreSQL 16)
```bash
cp .env.example .env
docker compose up --build
```

### Run CLI Demos, Benchmarks & Full Test Suite
```powershell
python scripts/run_phase1_demo.py      # Phase 1: Event-Log Generator + SQL KPIs
python scripts/run_phase2_demo.py      # Phase 2: Process Mining + Mermaid DFG
python scripts/run_phase3_demo.py      # Phase 3: ML SLA Risk Training & Live Scoring
python scripts/run_phase4_demo.py      # Phase 4: Bilingual AI Copilot + 24-Case Evals
python scripts/run_phase6_benchmark.py # Phase 6: BPI Challenge IEEE 1849 .XES Benchmark

# Run all 24 automated unit, integration, HTTP API & security tests
python -m unittest discover -s tests -v
```

---

## REST API Reference (`/docs`)

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Interactive Enterprise Web Dashboard |
| `GET` | `/api/health` | Service health, DB/ML status & active AI provider |
| `GET` | `/api/analytics/summary` | Executive portfolio KPIs (SQL) |
| `GET` | `/api/analytics/loan-types` | SLA breach & cycle-time breakdown by loan type |
| `GET` | `/api/analytics/rework-channels` | Document rework rate & cost by submission channel |
| `GET` | `/api/mining/dfg` | Discovered DFG nodes, P90 edges, bottlenecks & Mermaid code |
| `GET` | `/api/mining/variants` | Top trace variants (Happy Path vs. Rework) |
| `GET` | `/api/mining/conformance` | Declarative conformance violations & exposure |
| `GET` | `/api/mining/financial-roi` | Avoidable waste & What-If annualized ROI scenarios |
| `GET` | `/api/ml/metrics` | 3-model holdout benchmark & global feature importance |
| `GET` | `/api/ml/open-risks` | Live ML SLA risk watchlist for in-flight open loans |
| `POST` | `/api/copilot/ask` | Bilingual (EN/SQ) AI Copilot with AST-guarded SQL & traces |
| `GET` | `/api/copilot/audit-logs` | Persistent AI governance log (`ai_audit_logs`) |
| `GET` | `/api/copilot/eval-report` | 24-case bilingual & red-team AI evaluation scorecard |
| `POST` | `/api/upload/event-log` | Ingest custom `.csv` or IEEE `.xes` event logs live |

---

## Project Structure

```text
proclens-ai/
├── .github/workflows/ci.yml        # GitHub Actions CI + 24-case AI Eval Gate
├── Dockerfile                      # Non-root Python 3.12 production container
├── docker-compose.yml              # FastAPI + PostgreSQL 16 orchestration
├── data/samples/                   # BPI Challenge 2012-style IEEE .xes sample
├── docs/discovered_process_map.md  # Auto-generated Mermaid DFG process map
├── models/                         # Saved ML benchmark & AI eval JSON scorecards
├── scripts/                        # End-to-end CLI pipelines & dashboard launcher
├── src/proclens/
│   ├── data/                       # Realistic enterprise event-log generator
│   ├── db/                         # SQLite & PostgreSQL 16 schemas + ingestion
│   ├── analytics/                  # Analytical SQL KPI queries (LEAD(), EXISTS)
│   ├── mining/                     # DFG, Variants, Conformance, ROI & IEEE XES parser
│   ├── ml/                         # Leak-free prefix features, 3-model trainer & live scorer
│   ├── ai/                         # sqlglot AST guardrail, Gemini/Hybrid LLM, Audit & Evals
│   ├── api/                        # FastAPI REST application (14 endpoints)
│   └── web/                        # Interactive Web Dashboard (HTML/CSS/JS)
└── tests/                          # 24 automated unit, HTTP API & security tests
```

---

## Roadmap

- [x] **Phase 1:** Project Architecture, Enterprise Loan Approval Event-Log Generator, Relational DB Schema & SQL KPI Engine
- [x] **Phase 2:** Process Mining Engine (DFG, P90 Bottlenecks, Trace Variants, Conformance Checking, Financial ROI & IEEE XES Parser)
- [x] **Phase 3:** Machine Learning SLA Breach Risk Predictor (Leak-Free Prefix Features, 3-Model Benchmark & Live Risk Scorer)
- [x] **Phase 4:** Bilingual AI Analyst Copilot (EN/SQ) with 5-Layer `sqlglot` AST Guardrails, Persistent Audit Logs & 24-Case Eval Suite
- [x] **Phase 5:** FastAPI REST Backend (14 Endpoints) & Interactive Enterprise Web Dashboard
- [x] **Phase 6:** Production Docker + PostgreSQL 16 Schema, GitHub Actions CI Eval Gate, BPI Challenge `.xes` Benchmark & Executive Docs
