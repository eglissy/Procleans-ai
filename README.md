# ProcLens AI

**Enterprise Process Mining, SLA Risk Prediction & Bilingual AI Analytics Platform (EN / SQ)**

ProcLens AI ingests enterprise event logs (CSV / XES), discovers real business processes, detects operational bottlenecks and compliance violations, predicts SLA breach risk using Machine Learning, and provides a guarded bilingual (English & Albanian) AI Analytics Copilot backed by safe SQL execution.

---

## Project Roadmap

- [x] **Phase 1:** Project Architecture, Enterprise Loan Approval Event-Log Generator, Relational DB Schema & SQL KPI Engine
- [x] **Phase 2:** Process Mining Engine (Process Discovery DFG, Bottlenecks p90, Variants, Conformance Checking, Financial ROI & IEEE XES Parser)
- [x] **Phase 3:** Machine Learning SLA Breach Risk Predictor (Leak-Free Prefix Features, 3-Model Benchmark, Feature Importance & Live Open-Case Risk Scorer)
- [x] **Phase 4:** Bilingual AI Analyst Copilot (EN/SQ) with Multi-Layer `sqlglot` AST Guardrails, Persistent Audit Logs, Gemini + Hybrid Providers & 24-Case Eval Suite
- [ ] **Phase 5:** FastAPI REST Backend & Interactive Web Dashboard
- [ ] **Phase 6:** Docker Compose (PostgreSQL), GitHub Actions CI & Public Dataset Benchmarking

---

## Quick Start

```powershell
# Phase 1: Generate Loan Approval Event Log -> Ingest SQLite DB -> SQL KPI Report
python scripts/run_phase1_demo.py

# Phase 2: Process Mining Engine (DFG, Bottlenecks, Conformance, Financial ROI & Mermaid Map)
python scripts/run_phase2_demo.py

# Phase 3: Train ML Models & Score Live Open Loans for SLA Breach Risk
python scripts/run_phase3_demo.py

# Phase 4: Bilingual AI Analyst Copilot (EN/SQ) + 24-Case Eval & Red-Team Suite
# Optional: set $env:GEMINI_API_KEY="your-key" to enable live Gemini 2.5 Flash mode
python scripts/run_phase4_demo.py

# Run all automated tests (Phase 1 + Phase 2 + Phase 3 + Phase 4)
python -m unittest discover -s tests -v
```
