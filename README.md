# ProcLens AI

**Enterprise Process Mining, SLA Risk Prediction & Bilingual AI Analytics Platform (EN / SQ)**

ProcLens AI ingests enterprise event logs (CSV / XES), discovers real business processes, detects operational bottlenecks and compliance violations, predicts SLA breach risk using Machine Learning, and provides a guarded bilingual (English & Albanian) AI Analytics Copilot backed by safe SQL execution.

---

## Project Roadmap

- [x] **Phase 1:** Project Architecture, Enterprise Loan Approval Event-Log Generator, Relational DB Schema & SQL KPI Engine
- [x] **Phase 2:** Process Mining Engine (Process Discovery DFG, Bottlenecks p90, Variants, Conformance Checking, Financial ROI & IEEE XES Parser)
- [x] **Phase 3:** Machine Learning SLA Breach Risk Predictor (Leak-Free Prefix Features, 3-Model Benchmark, Feature Importance & Live Open-Case Risk Scorer)
- [x] **Phase 4:** Bilingual AI Analyst Copilot (EN/SQ) with Multi-Layer `sqlglot` AST Guardrails, Persistent Audit Logs, Gemini + Hybrid Providers & 24-Case Eval Suite
- [x] **Phase 5:** FastAPI REST Backend (14 Endpoints + OpenAPI Swagger) & Interactive Enterprise Web Dashboard (Charts, Live Mermaid DFG, ML Watchlist, CSV/XES Upload & Bilingual AI Chat)
- [ ] **Phase 6:** Docker Compose (PostgreSQL), GitHub Actions CI & Public Dataset Benchmarking

---

## Quick Start

```powershell
# Launch the Interactive Web Dashboard & FastAPI REST API
# Dashboard: http://127.0.0.1:8000 | Swagger Docs: http://127.0.0.1:8000/docs
python scripts/run_dashboard.py

# Or run individual phase CLI pipelines:
python scripts/run_phase1_demo.py   # Phase 1: Generate + SQL KPIs
python scripts/run_phase2_demo.py   # Phase 2: Process Mining + Mermaid DFG
python scripts/run_phase3_demo.py   # Phase 3: ML SLA Risk Training & Scoring
python scripts/run_phase4_demo.py   # Phase 4: Bilingual AI Copilot + 24-Case Evals

# Run full automated test suite (Phases 1–5)
python -m unittest discover -s tests -v
```
