# ProcLens AI

**Enterprise Process Mining, SLA Risk Prediction & Bilingual AI Analytics Platform (EN / SQ)**

ProcLens AI ingests enterprise event logs (CSV / XES), discovers real business processes, detects operational bottlenecks and compliance violations, predicts SLA breach risk using Machine Learning, and provides a guarded bilingual (English & Albanian) AI Analytics Copilot backed by safe SQL execution.

---

## Project Roadmap

- [x] **Phase 1:** Project Architecture, Enterprise Loan Approval Event-Log Generator, Relational DB Schema & SQL KPI Engine
- [ ] **Phase 2:** Process Mining Engine (Process Discovery, Bottlenecks, Conformance Checking & Financial Impact)
- [ ] **Phase 3:** Machine Learning SLA Breach Risk Predictor
- [ ] **Phase 4:** Bilingual AI Analyst Copilot (EN/SQ) with Safe NL-to-SQL Guardrails & Automated Eval Suite
- [ ] **Phase 5:** FastAPI REST Backend & Interactive Web Dashboard
- [ ] **Phase 6:** Docker Compose (PostgreSQL), GitHub Actions CI & Public Dataset Benchmarking

---

## Quick Start (Phase 1)

```powershell
# Run the Phase 1 end-to-end pipeline (Generate -> Ingest -> SQL KPI Report)
python scripts/run_phase1_demo.py

# Run automated tests
python -m unittest discover -s tests -v
```
