"""FastAPI REST Backend for ProcLens AI.

Exposes all Phase 1–4 engines over typed, OpenAPI-documented REST endpoints
and serves the interactive Enterprise Web Dashboard at `/`.
"""

from __future__ import annotations

import csv
import json
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from proclens import __version__
from proclens.ai import ProcLensCopilot, run_eval_suite
from proclens.ai.audit import get_recent_audit_logs
from proclens.ai.evaluator import DEFAULT_EVAL_REPORT_PATH
from proclens.analytics.cases_service import get_case_timeline, list_cases
from proclens.analytics.kpi_queries import (
    get_bottleneck_transitions,
    get_compliance_violations,
    get_executive_summary,
    get_kpis_by_loan_type,
    get_rework_by_channel,
)
from proclens.auth import (
    AuthenticatedUser,
    authenticate_user,
    create_access_token,
    ensure_auth_seeded,
    list_demo_accounts,
    verify_access_token,
)
from proclens.auth.rbac import get_default_demo_admin
from proclens.config import DEFAULT_DB_PATH, DEFAULT_EVENT_LOG_CSV
from proclens.data.generator import generate_loan_event_log
from proclens.db.repository import ingest_event_log_csv
from proclens.mining import (
    SimulationParams,
    analyze_financial_impact,
    analyze_organization,
    analyze_variants,
    discover_dfg,
    export_dfg_to_mermaid,
    parse_xes_file,
    run_conformance_check,
    run_counterfactual_simulation,
)
from proclens.ml import predict_open_cases_risk, train_and_evaluate_sla_model
from proclens.ml.trainer import DEFAULT_METRICS_PATH, DEFAULT_MODEL_PATH
from proclens.reports import generate_executive_pdf_bytes

WEB_DIR = Path(__file__).resolve().parents[1] / "web"
STATIC_DIR = WEB_DIR / "static"


class CopilotAskRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=1000)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=160)
    password: str = Field(..., min_length=4, max_length=128)


class EventLogUploadRequest(BaseModel):
    filename: str = Field(..., min_length=3, max_length=255)
    content: str = Field(..., min_length=10)
    process_name: str = Field(default="Uploaded Event Log", max_length=120)


def _ensure_bootstrap(
    db_path: Path,
    model_path: Path,
    metrics_path: Path,
) -> None:
    """Guarantee DB, RBAC seed accounts, and trained ML model exist on first startup."""
    if not db_path.exists():
        csv_path = generate_loan_event_log(output_csv=DEFAULT_EVENT_LOG_CSV)
        ingest_event_log_csv(csv_path=csv_path, db_path=db_path)
    ensure_auth_seeded(db_path=db_path)
    if not model_path.exists() or not metrics_path.exists():
        train_and_evaluate_sla_model(
            db_path=db_path,
            model_output_path=model_path,
            metrics_output_path=metrics_path,
        )


def create_app(
    db_path: Path = DEFAULT_DB_PATH,
    model_path: Path = DEFAULT_MODEL_PATH,
    metrics_path: Path = DEFAULT_METRICS_PATH,
    eval_report_path: Path = DEFAULT_EVAL_REPORT_PATH,
) -> FastAPI:
    """Application factory so tests and production can inject isolated paths."""

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        _ensure_bootstrap(db_path=db_path, model_path=model_path, metrics_path=metrics_path)
        yield

    application = FastAPI(
        title="ProcLens AI — Enterprise Process Mining & AI Analytics API",
        description=(
            "REST API powering Process Discovery (DFG), Conformance Auditing, "
            "Financial ROI Simulation, Leak-Free ML SLA Breach Risk Prediction, "
            "and a Guarded Bilingual (EN/SQ) AI Analyst Copilot."
        ),
        version=__version__,
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    if STATIC_DIR.exists():
        application.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    # ------------------------------------------------------------------
    # RBAC Authentication Dependencies (Issue #3)
    # ------------------------------------------------------------------
    def get_current_user(
        authorization: str | None = Header(default=None),
    ) -> AuthenticatedUser:
        if not authorization:
            return get_default_demo_admin(db_path=db_path)
        if not authorization.lower().startswith("bearer "):
            raise HTTPException(status_code=401, detail="Invalid Authorization header format.")
        token = authorization.split(" ", 1)[1].strip()
        try:
            return verify_access_token(token)
        except ValueError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

    def require_permission(permission: str):
        def _checker(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
            if not user.has_permission(permission):
                raise HTTPException(
                    status_code=403,
                    detail=f"Role `{user.role}` lacks required permission `{permission}`.",
                )
            return user

        return _checker

    # ------------------------------------------------------------------
    # Auth Endpoints (RBAC Multi-Branch Login)
    # ------------------------------------------------------------------
    @application.post("/api/auth/login", tags=["Auth & RBAC"])
    def api_login(payload: LoginRequest) -> dict[str, Any]:
        user = authenticate_user(payload.email, payload.password, db_path=db_path)
        if user is None:
            raise HTTPException(status_code=401, detail="Invalid email or password.")
        token = create_access_token(user)
        return {
            "access_token": token,
            "token_type": "bearer",
            "user": user.model_dump(),
        }

    @application.get("/api/auth/me", tags=["Auth & RBAC"])
    def api_me(user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
        return user.model_dump()

    @application.get("/api/auth/demo-accounts", tags=["Auth & RBAC"])
    def api_demo_accounts() -> list[dict[str, str | None]]:
        ensure_auth_seeded(db_path=db_path)
        return list_demo_accounts()

    # ------------------------------------------------------------------
    # Web Dashboard Entry Point & Health Check
    # ------------------------------------------------------------------
    @application.get("/", include_in_schema=False)
    def serve_dashboard() -> FileResponse:
        index_file = WEB_DIR / "index.html"
        if not index_file.exists():
            raise HTTPException(status_code=404, detail="Web dashboard not found.")
        return FileResponse(index_file, headers={"Cache-Control": "no-cache"})

    @application.get("/api/health", tags=["System"])
    def health_check() -> dict[str, Any]:
        copilot = ProcLensCopilot(db_path=db_path, model_path=model_path, enable_audit_log=False)
        return {
            "status": "healthy",
            "version": __version__,
            "database_ready": db_path.exists(),
            "ml_model_ready": model_path.exists(),
            "ai_provider": copilot.provider.provider_name,
        }

    # ------------------------------------------------------------------
    # Phase 1: SQL KPI Analytics
    # ------------------------------------------------------------------
    @application.get("/api/analytics/summary", tags=["Analytics"])
    def api_executive_summary() -> dict[str, Any]:
        return get_executive_summary(db_path=db_path)

    @application.get("/api/analytics/loan-types", tags=["Analytics"])
    def api_kpis_by_loan_type() -> list[dict[str, Any]]:
        return get_kpis_by_loan_type(db_path=db_path)

    @application.get("/api/analytics/rework-channels", tags=["Analytics"])
    def api_rework_by_channel() -> list[dict[str, Any]]:
        return get_rework_by_channel(db_path=db_path)

    @application.get("/api/analytics/bottlenecks", tags=["Analytics"])
    def api_bottleneck_transitions(limit: int = Query(default=8, ge=1, le=50)) -> list[dict[str, Any]]:
        return get_bottleneck_transitions(limit=limit, db_path=db_path)

    # ------------------------------------------------------------------
    # Phase 2: Process Mining Engine
    # ------------------------------------------------------------------
    @application.get("/api/mining/dfg", tags=["Process Mining"])
    def api_discover_dfg(min_edge_frequency: int = Query(default=5, ge=1, le=500)) -> dict[str, Any]:
        dfg = discover_dfg(db_path=db_path, min_edge_frequency=1)
        mermaid = export_dfg_to_mermaid(dfg, min_edge_frequency=min_edge_frequency)
        return {
            **dfg.model_dump(),
            "mermaid_diagram": mermaid,
        }

    @application.get("/api/mining/variants", tags=["Process Mining"])
    def api_process_variants(top_n: int = Query(default=8, ge=1, le=30)) -> list[dict[str, Any]]:
        return [v.model_dump() for v in analyze_variants(db_path=db_path, top_n=top_n)]

    @application.get("/api/mining/conformance", tags=["Process Mining"])
    def api_conformance_audit(
        threshold_eur: float = Query(default=25_000.0, ge=0.0),
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        report = run_conformance_check(
            db_path=db_path,
            manager_approval_threshold_eur=threshold_eur,
        )
        if user.allowed_branch:
            scoped = [v for v in report.violations if v.branch == user.allowed_branch]
            report.violations = scoped
            report.high_severity_exposure_eur = round(
                sum(v.financial_exposure_eur for v in scoped if v.severity == "high"),
                2,
            )
        return report.model_dump()

    @application.get("/api/mining/financial-roi", tags=["Process Mining"])
    def api_financial_roi() -> dict[str, Any]:
        return analyze_financial_impact(db_path=db_path).model_dump()

    @application.get("/api/mining/organization", tags=["Process Mining"])
    def api_organizational_mining() -> dict[str, Any]:
        return analyze_organization(db_path=db_path).model_dump()

    @application.post("/api/mining/simulate", tags=["Process Mining"])
    def api_counterfactual_simulation(params: SimulationParams) -> dict[str, Any]:
        return run_counterfactual_simulation(params=params, db_path=db_path).model_dump()

    # ------------------------------------------------------------------
    # Case Explorer & Event-Trace Timeline Inspector
    # ------------------------------------------------------------------
    @application.get("/api/cases", tags=["Cases"])
    def api_list_cases(
        branch: str | None = Query(default=None),
        loan_type: str | None = Query(default=None),
        channel: str | None = Query(default=None),
        status: str | None = Query(default=None),
        search: str | None = Query(default=None),
        limit: int = Query(default=40, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        effective_branch = user.allowed_branch or branch
        return list_cases(
            db_path=db_path,
            branch=effective_branch,
            loan_type=loan_type,
            channel=channel,
            status=status,
            search=search,
            limit=limit,
            offset=offset,
        )

    @application.get("/api/cases/{case_id}", tags=["Cases"])
    def api_case_timeline(
        case_id: str,
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        result = get_case_timeline(case_id=case_id, db_path=db_path, model_path=model_path)
        if result is None:
            raise HTTPException(status_code=404, detail=f"Case `{case_id}` not found.")
        if user.allowed_branch and result["case"]["branch"] != user.allowed_branch:
            raise HTTPException(
                status_code=403,
                detail=(
                    f"Access denied: case `{case_id}` belongs to `{result['case']['branch']}`, "
                    f"outside role scope `{user.allowed_branch}`."
                ),
            )
        return result

    # ------------------------------------------------------------------
    # Phase 3: ML SLA Breach Risk Predictor
    # ------------------------------------------------------------------
    @application.get("/api/ml/metrics", tags=["Machine Learning"])
    def api_ml_metrics() -> dict[str, Any]:
        if not metrics_path.exists():
            report = train_and_evaluate_sla_model(
                db_path=db_path,
                model_output_path=model_path,
                metrics_output_path=metrics_path,
            )
            return report.model_dump()
        return json.loads(metrics_path.read_text(encoding="utf-8"))

    @application.get("/api/ml/open-risks", tags=["Machine Learning"])
    def api_open_loan_risks(
        risk_level: Literal["ALL", "CRITICAL", "HIGH", "MEDIUM", "LOW"] = Query(default="ALL"),
        limit: int = Query(default=50, ge=1, le=200),
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> dict[str, Any]:
        preds = predict_open_cases_risk(db_path=db_path, model_path=model_path)
        if user.allowed_branch:
            preds = [p for p in preds if p.branch == user.allowed_branch]
        counts = {
            "CRITICAL": sum(1 for p in preds if p.risk_level == "CRITICAL"),
            "HIGH": sum(1 for p in preds if p.risk_level == "HIGH"),
            "MEDIUM": sum(1 for p in preds if p.risk_level == "MEDIUM"),
            "LOW": sum(1 for p in preds if p.risk_level == "LOW"),
        }
        filtered = preds if risk_level == "ALL" else [p for p in preds if p.risk_level == risk_level]
        return {
            "total_open_cases": len(preds),
            "scoped_branch": user.allowed_branch or "ALL",
            "risk_counts": counts,
            "cases": [p.model_dump() for p in filtered[:limit]],
        }

    @application.post("/api/ml/retrain", tags=["Machine Learning"])
    def api_retrain_ml(
        _user: AuthenticatedUser = Depends(require_permission("ml:retrain")),
    ) -> dict[str, Any]:
        report = train_and_evaluate_sla_model(
            db_path=db_path,
            model_output_path=model_path,
            metrics_output_path=metrics_path,
        )
        return report.model_dump()

    # ------------------------------------------------------------------
    # Phase 4: Bilingual AI Analyst Copilot & Governance
    # ------------------------------------------------------------------
    @application.post("/api/copilot/ask", tags=["AI Copilot"])
    def api_copilot_ask(
        payload: CopilotAskRequest,
        user: AuthenticatedUser = Depends(require_permission("copilot:ask")),
    ) -> dict[str, Any]:
        copilot = ProcLensCopilot(
            db_path=db_path,
            model_path=model_path,
            enable_audit_log=True,
            allowed_branch=user.allowed_branch,
        )
        return copilot.ask(payload.question).model_dump()

    @application.get("/api/copilot/audit-logs", tags=["AI Copilot"])
    def api_audit_logs(
        limit: int = Query(default=20, ge=1, le=100),
        _user: AuthenticatedUser = Depends(require_permission("audit:read")),
    ) -> list[dict[str, Any]]:
        return get_recent_audit_logs(limit=limit, db_path=db_path)

    @application.get("/api/copilot/eval-report", tags=["AI Copilot"])
    def api_eval_report(run_fresh: bool = Query(default=False)) -> dict[str, Any]:
        if run_fresh or not eval_report_path.exists():
            report = run_eval_suite(
                db_path=db_path,
                model_path=model_path,
                report_output_path=eval_report_path,
            )
            return report.model_dump()
        return json.loads(eval_report_path.read_text(encoding="utf-8"))

    # ------------------------------------------------------------------
    # Executive PDF Export (Issue #5)
    # ------------------------------------------------------------------
    @application.get("/api/reports/executive.pdf", tags=["Reports"])
    def api_export_executive_pdf(
        _user: AuthenticatedUser = Depends(require_permission("reports:export")),
    ) -> Response:
        pdf_bytes = generate_executive_pdf_bytes(
            db_path=db_path,
            model_path=model_path,
            metrics_path=metrics_path,
            eval_report_path=eval_report_path,
        )
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": 'attachment; filename="proclens_executive_report.pdf"'
            },
        )

    # ------------------------------------------------------------------
    # Custom Event-Log Ingestion (.CSV or IEEE .XES)
    # ------------------------------------------------------------------
    @application.post("/api/upload/event-log", tags=["Data Ingestion"])
    def api_upload_event_log(
        payload: EventLogUploadRequest,
        _user: AuthenticatedUser = Depends(require_permission("logs:upload")),
    ) -> dict[str, Any]:
        ext = Path(payload.filename).suffix.lower()
        if ext not in {".csv", ".xes"}:
            raise HTTPException(
                status_code=400,
                detail="Only `.csv` and IEEE `.xes` event-log files are supported.",
            )

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            if ext == ".csv":
                csv_file = tmp_dir / "uploaded.csv"
                csv_file.write_text(payload.content, encoding="utf-8")
            else:
                xes_file = tmp_dir / "uploaded.xes"
                xes_file.write_text(payload.content, encoding="utf-8")
                events = parse_xes_file(xes_file)
                if not events:
                    raise HTTPException(status_code=400, detail="No valid events found in XES file.")
                csv_file = tmp_dir / "converted.csv"
                with csv_file.open("w", newline="", encoding="utf-8") as f:
                    writer = csv.DictWriter(f, fieldnames=list(events[0].keys()))
                    writer.writeheader()
                    writer.writerows(events)

            try:
                stats = ingest_event_log_csv(
                    csv_path=csv_file,
                    db_path=db_path,
                    process_name=payload.process_name,
                    replace_existing=True,
                )
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"Failed to ingest event log: {exc}") from exc

        return {
            "status": "ingested",
            "filename": payload.filename,
            **stats,
        }

    return application


app = create_app()
