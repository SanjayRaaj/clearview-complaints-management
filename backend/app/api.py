"""HTTP API (T-2.5 .. T-2.9, T-4.8). Every route names its roles; the route-inventory test enforces it.

Responses carry references and projections only. ``complaint_text`` appears solely on the detail endpoint.
Errors are generic (``{"error": ...}``); nothing internal is returned to a client.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import timedelta
from decimal import Decimal
from typing import Annotated, Any, Final, Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from backend.app import auth
from backend.app.auth import OPERATOR, READ, REVIEW, Principal, RoleGuard
from backend.app.db import connect, one
from backend.app.orchestrator import CaseNotRunnableError, Orchestrator, demo_clock
from backend.app.review import PIPELINE_STATES, ReviewService
from backend.app.settings import Settings
from backend.app.tools import FaultPlan

Conn = psycopg.Connection[dict[str, Any]]
router = APIRouter()

ComplaintId = Annotated[str, Path(pattern=r"^CMP-[0-9]{4}$")]
STATUSES = Literal[
    "Received",
    "Triaged",
    "EvidenceCompiled",
    "PolicyDetermined",
    "Drafted",
    "PendingHumanReview",
    "ExceptionQueue",
    "Dispatched",
    "Investigations",
]
REASONS = Literal[
    "vulnerable_customer",
    "vulnerability_undetermined",
    "redress_above_150",
    "stp_not_eligible",
    "evidence_gap",
    "policy_ambiguous",
    "authority_unresolved",
    "legal_threat",
    "fca_deadline_lt_48h",
    "agent_or_tool_failure",
]
SORTS: Final[dict[str, str]] = {
    "received_at": "received_at",
    "complaint_id": "complaint_id",
    "priority": "priority",
    "status": "status",
}
AGENTS: Final[tuple[str, ...]] = ("triage-agent", "evidence-agent", "policy-agent", "draft-agent")
KPI_DEFINITIONS: Final[dict[str, str]] = {
    "total_active": "Complaints not Dispatched and not in Investigations (DR-15).",
    "in_flight": "Complaints in Received, Triaged, EvidenceCompiled, PolicyDetermined or Drafted (DR-15).",
    "p1_breach_risk": "Open P1 complaints past 75% of the 4 h P1 target, from received_at (DR-15).",
    "avg_redress_gbp": "Mean effective redress over complaints where it is greater than 0 (DR-15).",
    "stp_rate": "Share of pipeline runs whose Draft handoff has stp.eligible = true. Eligibility only; "
    "nothing is auto-dispatched (DR-15).",
}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TokenRequest(Strict):
    subject: str = Field(min_length=3, max_length=40)
    role: Literal["analyst", "lead", "manager", "supervisor"]


class DecisionRequest(Strict):
    pathway: Literal["approve_dispatch", "request_retriage", "escalate_investigations"]
    reason: str | None = Field(default=None, max_length=500)


class OverrideRequest(Strict):
    amount_gbp: Decimal = Field(ge=0, le=1_000_000, decimal_places=2)
    justification: str = Field(max_length=500)


class LetterRequest(Strict):
    body: str = Field(min_length=1, max_length=20_000)


class AcknowledgeRequest(Strict):
    reasons: list[REASONS] = Field(min_length=1, max_length=10)


class BatchRequest(Strict):
    complaint_ids: list[Annotated[str, Field(pattern=r"^CMP-[0-9]{4}$")]] | None = Field(
        default=None, max_length=300
    )
    all_received: bool = False
    limit: int = Field(default=300, ge=1, le=300)


# -- dependencies --------------------------------------------------------------------------------------
def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def app_conn(request: Request) -> Iterator[Conn]:
    conn = connect(_settings(request).app_dsn)
    try:
        yield conn
    finally:
        conn.close()


def audit_conn(request: Request) -> Iterator[Conn]:
    conn = connect(_settings(request).audit_dsn)
    try:
        yield conn
    finally:
        conn.close()


AppConn = Annotated[Conn, Depends(app_conn)]
AuditConn = Annotated[Conn, Depends(audit_conn)]


def _faults(request: Request) -> FaultPlan:
    plan: FaultPlan = request.app.state.faults
    return plan


def review_service(request: Request, app: AppConn, audit: AuditConn) -> ReviewService:
    return ReviewService(app, audit, faults=_faults(request))


Reviews = Annotated[ReviewService, Depends(review_service)]


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Not found")


def _iso(value: Any) -> str | None:
    return None if value is None else str(value.isoformat())


# -- health and demo auth ------------------------------------------------------------------------------
@router.get("/healthz", include_in_schema=False)
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.post("/auth/demo-token")
def demo_token(body: TokenRequest, request: Request) -> dict[str, Any]:
    """DEMO only (DR-14): exists only when DEMO_AUTH_ENABLED=true. No OIDC provider in this build."""
    settings = _settings(request)
    if not settings.demo_auth_enabled:
        raise _not_found()
    try:
        token = auth.issue_token(settings, body.subject, body.role)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid request") from None
    return {"access_token": token, "token_type": "bearer", "expires_in": settings.token_ttl_seconds,
            "label": "DEMO"}  # fmt: skip


# -- complaints ----------------------------------------------------------------------------------------
LIST_COLUMNS = (
    "complaint_id, channel, received_at, status, category, priority, sentiment_score, sentiment_band, "
    "vulnerability_status, flag_vulnerable, flag_legal_threat, flag_fca_deadline_lt_48h, "
    "redress_amount_gbp, current_run_id"
)


@router.get("/complaints")
def list_complaints(
    conn: AppConn,
    _: Annotated[Principal, READ],
    status: STATUSES | None = None,
    priority: Literal["P1", "P2", "P3"] | None = None,
    channel: Literal["Branch", "Call Centre", "Mobile App", "Email", "Social Media"] | None = None,
    sentiment_band: Literal["negative", "neutral", "positive"] | None = None,
    vulnerability: Literal["vulnerable", "not_vulnerable", "unknown"] | None = None,
    sort: Literal["received_at", "complaint_id", "priority", "status"] = "received_at",
    order: Literal["asc", "desc"] = "desc",
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    for column, value in (
        ("status", status),
        ("priority", priority),
        ("channel", channel),
        ("sentiment_band", sentiment_band),
        ("vulnerability_status", vulnerability),
    ):
        if value is not None:
            clauses.append(f"{column} = %s")  # column names come from this fixed tuple, values are bound
            params.append(value)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    total = int(one(conn.execute(f"SELECT count(*) AS n FROM complaints{where}", params).fetchone())["n"])  # noqa: S608
    direction = "DESC" if order == "desc" else "ASC"
    rows = conn.execute(
        f"SELECT {LIST_COLUMNS} FROM complaints{where} "  # noqa: S608 - fixed columns, bound values
        f"ORDER BY {SORTS[sort]} {direction} NULLS LAST, complaint_id ASC LIMIT %s OFFSET %s",
        [*params, page_size, (page - 1) * page_size],
    ).fetchall()
    return {"items": rows, "total": total, "page": page, "page_size": page_size,
            "sentiment_bands": {"negative": "score < -0.25", "positive": "score > 0.25",
                                "neutral": "otherwise", "label": "DEMO"}}  # fmt: skip


@router.get("/complaints/{complaint_id}")
def get_complaint(complaint_id: ComplaintId, conn: AppConn, _: Annotated[Principal, READ]) -> dict[str, Any]:
    row = conn.execute(
        f"SELECT {LIST_COLUMNS}, complaint_text FROM complaints WHERE complaint_id = %s",  # noqa: S608
        (complaint_id,),
    ).fetchone()
    if row is None:
        raise _not_found()
    return dict(row)


# -- runs, handoffs, MCP calls ---------------------------------------------------------------------------
def _run_or_404(conn: Conn, run_id: uuid.UUID) -> dict[str, Any]:
    row = conn.execute(
        "SELECT run_id, complaint_id, attempt_no, correlation_id, status, started_at, ended_at, "
        "retriage_reason_ref, prior_run_id FROM pipeline_runs WHERE run_id = %s",
        (run_id,),
    ).fetchone()
    if row is None:
        raise _not_found()
    return dict(row)


@router.get("/complaints/{complaint_id}/runs")
def list_runs(complaint_id: ComplaintId, conn: AppConn, _: Annotated[Principal, READ]) -> dict[str, Any]:
    if conn.execute("SELECT 1 FROM complaints WHERE complaint_id = %s", (complaint_id,)).fetchone() is None:
        raise _not_found()
    rows = conn.execute(
        "SELECT run_id, attempt_no, correlation_id, status, started_at, ended_at, retriage_reason_ref, "
        "prior_run_id FROM pipeline_runs WHERE complaint_id = %s ORDER BY attempt_no",
        (complaint_id,),
    ).fetchall()
    return {"complaint_id": complaint_id, "runs": rows}


@router.get("/runs/{run_id}")
def get_run(run_id: uuid.UUID, conn: AppConn, _: Annotated[Principal, READ]) -> dict[str, Any]:
    run = _run_or_404(conn, run_id)
    steps = conn.execute(
        "SELECT a.agent_run_id, a.agent_id, a.status, a.started_at, a.completed_at, a.confidence, "
        "h.payload #>> '{timestamps,received_at}' AS h_received, "
        "h.payload #>> '{timestamps,completed_at}' AS h_completed, "
        "h.payload #>> '{timestamps,handoff_at}' AS h_handoff "
        "FROM agent_runs a LEFT JOIN handoffs h ON h.agent_run_id = a.agent_run_id AND h.valid "
        "WHERE a.run_id = %s ORDER BY a.started_at, a.agent_run_id",
        (run_id,),
    ).fetchall()
    out_steps: list[dict[str, Any]] = []
    first_received: Any = None
    last_handoff: Any = None
    from datetime import datetime

    for s in steps:
        latency: int | None = None
        if s["h_received"] and s["h_completed"]:
            rec = datetime.fromisoformat(s["h_received"].replace("Z", "+00:00"))
            done = datetime.fromisoformat(s["h_completed"].replace("Z", "+00:00"))
            latency = int((done - rec).total_seconds() * 1000)
            first_received = rec if first_received is None else min(first_received, rec)
        if s["h_handoff"]:
            hand = datetime.fromisoformat(s["h_handoff"].replace("Z", "+00:00"))
            last_handoff = hand if last_handoff is None else max(last_handoff, hand)
        out_steps.append(
            {
                "agent_run_id": s["agent_run_id"],
                "agent_id": s["agent_id"],
                "status": s["status"],
                "started_at": s["started_at"],
                "completed_at": s["completed_at"],
                "confidence": s["confidence"],
                "latency_ms": latency,
            }
        )
    total = None
    if first_received is not None and last_handoff is not None:
        total = int((last_handoff - first_received).total_seconds() * 1000)
    return {**run, "agents": out_steps, "total_latency_ms": total}


@router.get("/runs/{run_id}/handoffs")
def run_handoffs(run_id: uuid.UUID, conn: AppConn, _: Annotated[Principal, READ]) -> dict[str, Any]:
    _run_or_404(conn, run_id)
    rows = conn.execute(
        "SELECT h.handoff_id, a.agent_id, h.schema_name, h.valid, h.validated_at, h.payload "
        "FROM handoffs h JOIN agent_runs a ON a.agent_run_id = h.agent_run_id "
        "WHERE a.run_id = %s ORDER BY a.started_at, h.validated_at",
        (run_id,),
    ).fetchall()
    return {"run_id": str(run_id), "handoffs": rows}


@router.get("/runs/{run_id}/mcp-calls")
def run_mcp_calls(run_id: uuid.UUID, conn: AppConn, _: Annotated[Principal, READ]) -> dict[str, Any]:
    _run_or_404(conn, run_id)
    rows = conn.execute(
        "SELECT call_ref, caller, tool, status, latency_ms, error_code, called_at FROM mcp_call_log "
        "WHERE run_id = %s ORDER BY called_at, call_ref",
        (run_id,),
    ).fetchall()
    return {"run_id": str(run_id), "calls": rows}


# -- pipeline triggers (T-4.8) --------------------------------------------------------------------------
def _run_one(request: Request, app: Conn, audit: Conn, complaint_id: str) -> dict[str, Any]:
    try:
        result = Orchestrator(app, audit, faults=_faults(request)).run_case(complaint_id)
    except CaseNotRunnableError:
        row = app.execute(
            "SELECT c.status, c.current_run_id, r.attempt_no FROM complaints c "
            "LEFT JOIN pipeline_runs r ON r.run_id = c.current_run_id WHERE c.complaint_id = %s",
            (complaint_id,),
        ).fetchone()
        if row is None:
            raise _not_found() from None
        # Idempotent (T-4.8): the existing run is returned and nothing is created.
        return {
            "complaint_id": complaint_id,
            "run_id": row["current_run_id"],
            "attempt_no": row["attempt_no"],
            "status": row["status"],
            "already_run": True,
        }
    return {
        "complaint_id": complaint_id,
        "run_id": result.run_id,
        "attempt_no": result.attempt_no,
        "status": result.complaint_status,
        "pipeline_status": result.status,
        "already_run": False,
    }


@router.post("/complaints/{complaint_id}/runs")
def start_run(
    complaint_id: ComplaintId,
    request: Request,
    app: AppConn,
    audit: AuditConn,
    _: Annotated[Principal, REVIEW],
) -> dict[str, Any]:
    return _run_one(request, app, audit, complaint_id)


@router.post("/runs/batch")
def start_batch(
    body: BatchRequest,
    request: Request,
    app: AppConn,
    audit: AuditConn,
    _: Annotated[Principal, OPERATOR],
) -> dict[str, Any]:
    if body.complaint_ids is not None:
        ids = list(dict.fromkeys(body.complaint_ids))
    elif body.all_received:
        ids = [
            r["complaint_id"]
            for r in app.execute(
                "SELECT complaint_id FROM complaints WHERE status = 'Received' "
                "ORDER BY complaint_id LIMIT %s",
                (body.limit,),
            ).fetchall()
        ]
    else:
        raise HTTPException(status_code=422, detail="Invalid request")
    results: list[dict[str, Any]] = []
    for cid in ids:
        try:
            results.append(_run_one(request, app, audit, cid))
        except HTTPException:
            results.append({"complaint_id": cid, "status": "not_found", "already_run": False})
    summary: dict[str, int] = {}
    for r in results:
        summary[r["status"]] = summary.get(r["status"], 0) + 1
    return {"requested": len(ids), "summary": summary, "results": results}


# -- audit ---------------------------------------------------------------------------------------------
@router.get("/audit")
def list_audit(
    conn: AppConn,
    _: Annotated[Principal, READ],
    complaint_id: Annotated[str | None, Query(pattern=r"^CMP-[0-9]{4}$")] = None,
    correlation_id: uuid.UUID | None = None,
    call_ref: Annotated[str | None, Query(pattern=r"^[A-Z]{2,3}-[0-9a-f]{10}$")] = None,
    event_type: Annotated[str | None, Query(pattern=r"^[a-z_]{3,40}$")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    if complaint_id:
        clauses.append("complaint_id = %s")
        params.append(complaint_id)
    if correlation_id:
        clauses.append("correlation_id = %s")
        params.append(correlation_id)
    if call_ref:
        clauses.append("refs -> 'mcp_call_refs' @> %s")
        params.append(Jsonb([call_ref]))
    if event_type:
        clauses.append("event_type = %s")
        params.append(event_type)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        "SELECT seq, record_id, correlation_id, complaint_id, actor, event_type, refs, note, created_at, "  # noqa: S608
        f"prev_hash, hash FROM audit_ledger{where} ORDER BY seq DESC LIMIT %s OFFSET %s",
        [*params, limit, offset],
    ).fetchall()
    return {"items": rows, "limit": limit, "offset": offset}


@router.get("/audit/verify")
def verify_audit(conn: AppConn, _: Annotated[Principal, READ]) -> dict[str, Any]:
    row = one(conn.execute("SELECT ok, checked, first_bad_seq FROM audit_verify()").fetchone())
    return {"ok": row["ok"], "checked": row["checked"], "first_bad_seq": row["first_bad_seq"]}


# -- review actions ------------------------------------------------------------------------------------
@router.get("/cases/{complaint_id}/review")
def review_view(complaint_id: ComplaintId, svc: Reviews, _: Annotated[Principal, READ]) -> dict[str, Any]:
    return svc.view(complaint_id)


@router.post("/cases/{complaint_id}/decision")
def decide(
    complaint_id: ComplaintId, body: DecisionRequest, svc: Reviews, who: Annotated[Principal, REVIEW]
) -> dict[str, Any]:
    return svc.decide(who, complaint_id, body.pathway, body.reason)


@router.post("/cases/{complaint_id}/redress-override")
def redress_override(
    complaint_id: ComplaintId, body: OverrideRequest, svc: Reviews, who: Annotated[Principal, REVIEW]
) -> dict[str, Any]:
    return svc.override_redress(who, complaint_id, body.amount_gbp, body.justification)


@router.put("/cases/{complaint_id}/letter")
def edit_letter(
    complaint_id: ComplaintId, body: LetterRequest, svc: Reviews, who: Annotated[Principal, REVIEW]
) -> dict[str, Any]:
    return svc.edit_letter(who, complaint_id, body.body)


@router.post("/cases/{complaint_id}/acknowledge-reasons")
def acknowledge_reasons(
    complaint_id: ComplaintId, body: AcknowledgeRequest, svc: Reviews, who: Annotated[Principal, REVIEW]
) -> dict[str, Any]:
    return {"acknowledged_reasons": svc.acknowledge(who, complaint_id, list(body.reasons))}


# -- exceptions, alerts, KPIs, monitor ---------------------------------------------------------------------
@router.get("/exceptions")
def list_exceptions(
    conn: AppConn,
    _: Annotated[Principal, READ],
    state: Literal["open", "returned_to_review", "closed"] = "open",
) -> dict[str, Any]:
    rows = conn.execute(
        "SELECT exception_id, complaint_id, run_id, code, agent_id, audit_ref, state, created_at "
        "FROM exception_queue WHERE state = %s ORDER BY created_at DESC LIMIT 200",
        (state,),
    ).fetchall()
    return {"items": rows}


@router.post("/exceptions/{exception_id}/return-to-review")
def return_to_review(
    exception_id: uuid.UUID, svc: Reviews, who: Annotated[Principal, REVIEW]
) -> dict[str, Any]:
    return svc.return_to_review(who, str(exception_id))


@router.get("/alerts")
def list_alerts(
    conn: AppConn,
    _: Annotated[Principal, READ],
    state: Literal["open", "acknowledged", "all"] = "open",
) -> dict[str, Any]:
    where = {"open": " WHERE acknowledged_by IS NULL", "acknowledged": " WHERE acknowledged_by IS NOT NULL",
             "all": ""}[state]  # fmt: skip
    rows = conn.execute(
        "SELECT alert_id, alert_type, complaint_id, raised_at, acknowledged_by, acknowledged_at "  # noqa: S608
        f"FROM alerts{where} ORDER BY raised_at DESC LIMIT 500"
    ).fetchall()
    return {"items": rows}


@router.post("/alerts/{alert_id}/acknowledge")
def acknowledge_alert(alert_id: uuid.UUID, svc: Reviews, who: Annotated[Principal, REVIEW]) -> dict[str, Any]:
    return svc.acknowledge_alert(who, str(alert_id))


@router.get("/kpis")
def kpis(conn: AppConn, _: Annotated[Principal, READ]) -> dict[str, Any]:
    closed = "('Dispatched','Investigations')"
    in_flight = tuple(PIPELINE_STATES)
    now = demo_clock()
    total_active = one(
        conn.execute(f"SELECT count(*) AS n FROM complaints WHERE status NOT IN {closed}").fetchone()  # noqa: S608
    )["n"]
    flight = one(
        conn.execute(
            "SELECT count(*) AS n FROM complaints WHERE status = ANY(%s)", (list(in_flight),)
        ).fetchone()
    )["n"]
    p1 = one(
        conn.execute(
            f"SELECT count(*) AS n FROM complaints WHERE priority = 'P1' AND status NOT IN {closed} "  # noqa: S608
            "AND received_at <= %s",
            (now - timedelta(hours=3),),  # 75% of the 4 h P1 target
        ).fetchone()
    )["n"]
    avg = one(
        conn.execute(
            "SELECT avg(eff) AS v FROM (SELECT COALESCE((SELECT o.amount_after_gbp FROM redress_overrides o "
            "WHERE o.complaint_id = c.complaint_id AND o.run_id = c.current_run_id "
            "ORDER BY o.created_at DESC, o.override_id DESC LIMIT 1), c.redress_amount_gbp) AS eff "
            "FROM complaints c) t WHERE eff > 0"
        ).fetchone()
    )["v"]
    stp = one(
        conn.execute(
            "SELECT count(*) AS total, count(*) FILTER (WHERE payload #>> '{payload,stp,eligible}' = 'true') "
            "AS eligible FROM handoffs WHERE schema_name = 'draft' AND valid"
        ).fetchone()
    )
    rate = float(stp["eligible"]) / float(stp["total"]) if stp["total"] else 0.0
    values: dict[str, Any] = {
        "total_active": int(total_active),
        "in_flight": int(flight),
        "p1_breach_risk": int(p1),
        "avg_redress_gbp": float(avg) if avg is not None else 0.0,
        "stp_rate": rate,
    }
    return {
        "kpis": {
            name: {"value": values[name], "definition": KPI_DEFINITIONS[name], "definition_label": "DEMO"}
            for name in KPI_DEFINITIONS
        },
        "stp_runs": {"eligible": int(stp["eligible"]), "total": int(stp["total"])},
        "as_of": now,
    }


@router.get("/monitor/agents")
def monitor_agents(conn: AppConn, _: Annotated[Principal, READ]) -> dict[str, Any]:
    stats = {
        r["agent_id"]: r
        for r in conn.execute(
            "SELECT agent_id, count(*) AS total, "
            "count(*) FILTER (WHERE status = 'completed') AS completed, "
            "count(*) FILTER (WHERE status = 'completed_with_gaps') AS completed_with_gaps, "
            "count(*) FILTER (WHERE status = 'failed') AS failed, "
            "count(*) FILTER (WHERE status = 'running') AS running, "
            "avg(extract(epoch FROM (completed_at - started_at)) * 1000) "
            "FILTER (WHERE completed_at IS NOT NULL) AS avg_latency_ms, avg(confidence) AS avg_confidence "
            "FROM agent_runs GROUP BY agent_id"
        ).fetchall()
    }
    agents: list[dict[str, Any]] = []
    for agent_id in AGENTS:
        r = stats.get(agent_id)
        agents.append(
            {
                "agent_id": agent_id,
                "total": int(r["total"]) if r else 0,
                "completed": int(r["completed"]) if r else 0,
                "completed_with_gaps": int(r["completed_with_gaps"]) if r else 0,
                "failed": int(r["failed"]) if r else 0,
                "running": int(r["running"]) if r else 0,
                "avg_latency_ms": float(r["avg_latency_ms"])
                if r and r["avg_latency_ms"] is not None
                else None,
                "avg_confidence": float(r["avg_confidence"])
                if r and r["avg_confidence"] is not None
                else None,
            }
        )
    recent = conn.execute(
        "SELECT run_id, complaint_id, attempt_no, status, started_at, ended_at, "
        "extract(epoch FROM (ended_at - started_at)) * 1000 AS total_ms "
        "FROM pipeline_runs ORDER BY created_at DESC LIMIT 25"
    ).fetchall()
    tools = conn.execute(
        "SELECT tool, count(*) AS calls, count(*) FILTER (WHERE status <> 'ok') AS errors "
        "FROM mcp_call_log GROUP BY tool ORDER BY tool"
    ).fetchall()
    return {"agents": agents, "recent_runs": recent, "mcp_tools": tools}


def guard_names() -> set[str]:
    """Used by tests: the dependency classes that count as an authorisation guard."""
    return {RoleGuard.__name__}
