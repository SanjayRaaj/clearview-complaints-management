"""MCP-compatible tool interfaces (DS-02): the four confirmed tool names, implemented locally.

Agents depend only on :class:`ToolBelt`. Each tool call returns a ``call_ref`` that is placed in the
handoff ``mcp_calls`` and written to the call log (INV-06). Payloads are never logged (INV-09).

Allow-lists per agent (plan AD-03 / prompt contracts section 2):
  triage   : context-broker-hybrid-query, audit-logger        (secure-query-executor: not used here)
  evidence : secure-query-executor, audit-logger
  policy   : context-broker-hybrid-query, audit-logger
  draft    : context-broker-hybrid-query, audit-logger
notification-service is never callable by an agent (INV-07).
"""

from __future__ import annotations

import hashlib
import itertools
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Final, Protocol

from backend.app import demo_knowledge as K

TOOLS: Final[tuple[str, ...]] = (
    "secure-query-executor",
    "context-broker-hybrid-query",
    "notification-service",
    "audit-logger",
)
AGENT_TOOLS: Final[dict[str, frozenset[str]]] = {
    "triage-agent": frozenset({"context-broker-hybrid-query", "audit-logger"}),
    "evidence-agent": frozenset({"secure-query-executor", "audit-logger"}),
    "policy-agent": frozenset({"context-broker-hybrid-query", "audit-logger"}),
    "draft-agent": frozenset({"context-broker-hybrid-query", "audit-logger"}),
}
EVIDENCE_SOURCES: Final[tuple[str, ...]] = (
    "t24_transactions",
    "cams_card_disputes",
    "crm_case_history",
    "call_transcripts",
)
RETRIEVAL_PURPOSES: Final[frozenset[str]] = frozenset(
    {
        "category_context",
        "priority_criterion",
        "vulnerability_markers",
        "legal_threat_definition",
        "fca_deadline_basis",
        "sentiment_scale",
        "channel_weighting_definition",
        "policy_rule",
        "redress_rule",
        "sop",
        "precedent",
        "brand_voice",
    }
)


class ToolError(Exception):
    """Generic tool failure. ``code`` is safe to surface; nothing else is."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class ToolNotPermittedError(ToolError):
    def __init__(self) -> None:
        super().__init__("tool_not_permitted")


@dataclass(frozen=True)
class ToolResult:
    call_ref: str
    data: dict[str, Any]


class CallLog(Protocol):
    def record(self, *, call_ref: str, run_id: str | None, caller: str, tool: str, status: str,
              latency_ms: int, error_code: str | None) -> None: ...  # fmt: skip


class AuditSink(Protocol):
    def append(self, *, correlation_id: str, complaint_id: str | None, actor: str, event_type: str,
               refs: dict[str, Any], note: str | None) -> str: ...  # fmt: skip


class EvidenceStore(Protocol):
    """Read-only access to the mock evidence sources (DR-21): agents pass only complaint_id and source."""

    def fetch(self, complaint_id: str, source: str, window_days: int | None, anchor: datetime | None
              ) -> list[dict[str, Any]] | None: ...  # fmt: skip


class LetterStorageError(Exception):
    """Letter could not be stored (draft.prompt.md F-8). Carries no content."""


class LetterStore(Protocol):
    """Stores a draft letter body and returns only its reference ``LTR-<uuid>`` (DR-20)."""

    def store(self, *, complaint_id: str, run_id: str | None, body: str) -> str: ...


class KnowledgeStore(Protocol):
    def category_for(self, correlation_id: str) -> str | None: ...


@dataclass
class FaultPlan:
    """Fault injection (DR-24). Only honoured when enabled; keys are (tool, purpose-or-source)."""

    enabled: bool = False
    faults: dict[tuple[str, str], str] = field(default_factory=dict)  # value: "always" | "once"

    def with_case(self, controls: dict[str, Any]) -> FaultPlan:
        """Per-case faults from ``demo_controls['faults']`` (``"tool:key": "always"|"once"``).

        Honoured only while injection is enabled (DR-24); otherwise the same plan is returned unchanged.
        """
        raw = controls.get("faults")
        if not self.enabled or not isinstance(raw, dict) or not raw:
            return self
        merged = dict(self.faults)
        for spec, mode in raw.items():
            tool, _, key = str(spec).partition(":")
            if tool and key and mode in ("always", "once"):
                merged[(tool, key)] = mode
        return FaultPlan(enabled=True, faults=merged)

    def should_fail(self, tool: str, key: str) -> bool:
        if not self.enabled:
            return False
        mode = self.faults.get((tool, key))
        if mode is None:
            return False
        if mode == "once":
            del self.faults[(tool, key)]
        return True


_ref_counter = itertools.count(1)
_ref_lock = threading.Lock()


def new_call_ref(tool: str) -> str:
    with _ref_lock:
        n = next(_ref_counter)
    stamp = datetime.now(UTC).strftime("%H%M%S%f")
    prefix = {"secure-query-executor": "SQE", "context-broker-hybrid-query": "HQ",
              "notification-service": "NS", "audit-logger": "AUD"}[tool]  # fmt: skip
    digest = hashlib.sha256(f"{tool}-{stamp}-{n}".encode()).hexdigest()[:10]
    return f"{prefix}-{digest}"


class ToolBelt:
    """The only door an agent has to the outside. Enforces the per-agent allow-list and logs calls."""

    def __init__(
        self,
        *,
        agent_id: str,
        run_id: str | None,
        correlation_id: str,
        complaint_id: str,
        evidence: EvidenceStore | None,
        knowledge: Callable[[str, dict[str, Any]], dict[str, Any]],
        audit: AuditSink,
        call_log: CallLog,
        faults: FaultPlan | None = None,
        agent_run_id: str | None = None,
        retries: int = 1,
    ) -> None:
        if agent_id not in AGENT_TOOLS:
            raise ValueError("unknown agent")  # INV-11: only four agents may hold a tool belt
        self._agent_id = agent_id
        self._run_id = run_id
        self._agent_run_id = agent_run_id
        self._retries = max(0, retries)  # DR-18: one retry on a transient failure
        self._correlation_id = correlation_id
        self._complaint_id = complaint_id
        self._evidence = evidence
        self._knowledge = knowledge
        self._audit = audit
        self._call_log = call_log
        self._faults = faults or FaultPlan()
        self.mcp_calls: list[dict[str, str]] = []

    # -- helpers ---------------------------------------------------------------------------------
    def _begin(self, tool: str) -> str:
        if tool not in AGENT_TOOLS[self._agent_id]:
            raise ToolNotPermittedError
        return new_call_ref(tool)

    def _finish(self, tool: str, call_ref: str, started: datetime, status: str, code: str | None) -> None:
        ms = int((datetime.now(UTC) - started).total_seconds() * 1000)
        self._call_log.record(call_ref=call_ref, run_id=self._run_id, caller=self._agent_id, tool=tool,
                              status=status, latency_ms=ms, error_code=code)  # fmt: skip
        self.mcp_calls.append({"tool": tool, "call_ref": call_ref})

    @property
    def agent_run_id(self) -> str | None:
        return self._agent_run_id

    # -- context-broker-hybrid-query ---------------------------------------------------------------
    def fault(self, kind: str) -> bool:
        """DR-24 hook for agent-level faults (for example ``schema_invalid``). False unless injected."""
        return self._faults.should_fail("agent", f"{self._agent_id}:{kind}")

    def hybrid_query(self, purpose: str, params: dict[str, Any] | None = None) -> ToolResult:
        tool = "context-broker-hybrid-query"
        if purpose not in RETRIEVAL_PURPOSES:
            call_ref = self._begin(tool)
            self._finish(tool, call_ref, datetime.now(UTC), "error", "invalid_request")
            raise ToolError("invalid_request")
        attempt = 0
        while True:
            call_ref = self._begin(tool)
            started = datetime.now(UTC)
            try:
                if self._faults.should_fail(tool, purpose):
                    raise ToolError("mcp_unavailable")
                request = {"purpose": purpose, "correlation_id": self._correlation_id, **(params or {})}
                data = self._knowledge(purpose, request)
            except ToolError as exc:
                self._finish(
                    tool, call_ref, started, "timeout" if exc.code == "mcp_unavailable" else "error", exc.code
                )
                if exc.code == "mcp_unavailable" and attempt < self._retries:
                    attempt += 1
                    continue
                raise
            self._finish(tool, call_ref, started, "ok", None)
            return ToolResult(call_ref, data)

    # -- secure-query-executor ---------------------------------------------------------------------
    def query_source(self, source: str, anchor: datetime | None = None) -> ToolResult:
        tool = "secure-query-executor"
        if source not in EVIDENCE_SOURCES or self._evidence is None:
            call_ref = self._begin(tool)
            self._finish(tool, call_ref, datetime.now(UTC), "error", "invalid_request")
            raise ToolError("invalid_request")
        window = 90 if source == "t24_transactions" else None
        attempt = 0
        while True:
            call_ref = self._begin(tool)
            started = datetime.now(UTC)
            try:
                if self._faults.should_fail(tool, source):
                    raise ToolError("mcp_unavailable")
                rows = self._evidence.fetch(self._complaint_id, source, window, anchor)
                if rows is None:
                    raise ToolError("source_unavailable")
            except ToolError as exc:
                self._finish(
                    tool, call_ref, started, "timeout" if exc.code == "mcp_unavailable" else "error", exc.code
                )
                if exc.code == "mcp_unavailable" and attempt < self._retries:
                    attempt += 1
                    continue
                raise
            self._finish(tool, call_ref, started, "ok", None)
            return ToolResult(call_ref, {"source": source, "records": rows, "window_days": window})

    # -- audit-logger ------------------------------------------------------------------------------
    def audit(
        self,
        *,
        event_type: str,
        evidence_refs: list[str],
        notes: list[str],
        extra: dict[str, Any] | None = None,
    ) -> str:
        """Append one ledger record; returns the audit reference. Raises ToolError on failure (F-7/F-9)."""
        tool = "audit-logger"
        call_ref = self._begin(tool)
        started = datetime.now(UTC)
        if self._faults.should_fail(tool, "write"):
            self._finish(tool, call_ref, started, "error", "audit_write_failed")
            raise ToolError("audit_write_failed")
        refs: dict[str, Any] = {
            "agent_run_id": self._agent_run_id,
            "mcp_call_refs": [c["call_ref"] for c in self.mcp_calls],
            "evidence_refs": evidence_refs,
            **(extra or {}),
        }
        try:
            audit_ref = self._audit.append(
                correlation_id=self._correlation_id,
                complaint_id=self._complaint_id,
                actor=self._agent_id,
                event_type=event_type,
                refs=refs,
                note="; ".join(notes) if notes else None,
            )
        except Exception as exc:  # noqa: BLE001 - any ledger failure is reported generically
            self._finish(tool, call_ref, started, "error", "audit_write_failed")
            raise ToolError("audit_write_failed") from exc
        self._finish(tool, call_ref, started, "ok", None)
        return audit_ref


def utcnow() -> datetime:
    return datetime.now(UTC)


def iso(ts: datetime) -> str:
    return ts.astimezone(UTC).isoformat().replace("+00:00", "Z")


# Re-exported so agents import constants from one place.
HITL_THRESHOLD_GBP: Final[float] = K.HITL_THRESHOLD_GBP
