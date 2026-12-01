"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

/** Calls the same-origin proxy. Never sends or reads a token; the cookie is httpOnly. */
export async function api<T>(
  method: "GET" | "POST" | "PUT",
  path: string,
  body?: unknown,
  query?: Record<string, string | number | undefined>,
): Promise<T> {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query ?? {})) {
    if (v !== undefined && v !== "") params.set(k, String(v));
  }
  const qs = params.toString();
  const res = await fetch(`/api/proxy${path}${qs ? `?${qs}` : ""}`, {
    method,
    headers: body === undefined ? undefined : { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    credentials: "same-origin",
    cache: "no-store",
  });
  if (res.status === 401 && typeof window !== "undefined") {
    window.location.assign("/login");
  }
  let data: unknown = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }
  if (!res.ok) {
    const msg =
      typeof data === "object" && data !== null && "error" in data
        ? String((data as { error: unknown }).error)
        : "Request failed";
    throw new ApiError(res.status, msg);
  }
  return data as T;
}

export type Loaded<T> = { data: T | null; error: string | null; loading: boolean; reload: () => void };

/** Loads once and on `reload()` or when `deps` change. Ignores stale responses. */
export function useLoad<T>(loader: () => Promise<T>, deps: readonly unknown[]): Loaded<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  const latest = useRef(0);
  const run = useRef(loader);
  run.current = loader;

  useEffect(() => {
    const mine = ++latest.current;
    setLoading(true);
    run
      .current()
      .then((d) => {
        if (mine === latest.current) {
          setData(d);
          setError(null);
        }
      })
      .catch((e: unknown) => {
        if (mine === latest.current) setError(e instanceof ApiError ? e.message : "Request failed");
      })
      .finally(() => {
        if (mine === latest.current) setLoading(false);
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tick, ...deps]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data, error, loading, reload };
}

// ---- response shapes (mirror backend/app/api.py and review.py) ---------------------------------------

export type Complaint = {
  complaint_id: string;
  channel: string;
  received_at: string;
  status: string;
  category: string | null;
  priority: string | null;
  sentiment_score: number | null;
  sentiment_band: string | null;
  vulnerability_status: string | null;
  flag_vulnerable: boolean | null;
  flag_legal_threat: boolean | null;
  flag_fca_deadline_lt_48h: boolean | null;
  redress_amount_gbp: number | string | null;
  current_run_id: string | null;
};
export type ComplaintDetail = Complaint & { complaint_text: string };
export type ComplaintList = { items: Complaint[]; total: number; page: number; page_size: number };

export type Kpi = { value: number; definition: string; definition_label: string };
export type Kpis = {
  kpis: Record<"total_active" | "in_flight" | "p1_breach_risk" | "avg_redress_gbp" | "stp_rate", Kpi>;
  stp_runs: { eligible: number; total: number };
  as_of: string;
};
export type Alert = {
  alert_id: string;
  alert_type: string;
  complaint_id: string;
  raised_at: string;
  acknowledged_by: string | null;
  acknowledged_at: string | null;
};
export type ExceptionRow = {
  exception_id: string;
  complaint_id: string;
  run_id: string;
  code: string;
  agent_id: string | null;
  audit_ref: string | null;
  state: string;
  created_at: string;
};
export type AgentStat = {
  agent_id: string;
  total: number;
  completed: number;
  completed_with_gaps: number;
  failed: number;
  running: number;
  avg_latency_ms: number | null;
  avg_confidence: number | null;
};
export type Monitor = {
  agents: AgentStat[];
  recent_runs: {
    run_id: string;
    complaint_id: string;
    attempt_no: number;
    status: string;
    started_at: string | null;
    ended_at: string | null;
    total_ms: number | null;
  }[];
  mcp_tools: { tool: string; calls: number; errors: number }[];
};
export type RunDetail = {
  run_id: string;
  complaint_id: string;
  attempt_no: number;
  status: string;
  correlation_id: string;
  total_latency_ms: number | null;
  agents: {
    agent_run_id: string;
    agent_id: string;
    status: string;
    confidence: number | string | null;
    latency_ms: number | null;
  }[];
};
export type Handoff = {
  handoff_id: string;
  agent_id: string;
  schema_name: string;
  valid: boolean;
  validated_at: string;
  payload: Record<string, unknown>;
};
export type McpCall = {
  call_ref: string;
  caller: string;
  tool: string;
  status: string;
  latency_ms: number | null;
  error_code: string | null;
  called_at: string;
};
export type AuditRow = {
  seq: number;
  correlation_id: string | null;
  complaint_id: string | null;
  actor: string;
  event_type: string;
  refs: Record<string, unknown>;
  note: string | null;
  created_at: string;
  hash: string;
};
export type ReviewView = {
  complaint_id: string;
  status: string;
  run_id: string | null;
  attempt_no: number | null;
  draft: null | {
    stp: { eligible: boolean; confidence: number; threshold: number };
    hard_stops: Record<string, boolean>;
    decision_pathways_available: string[];
    proposed_redress_gbp: number;
    effective_redress_gbp: number;
    band: string | null;
    required_authority: string | null;
    review_reasons: string[];
    acknowledged_reasons: string[];
    unacknowledged_reasons: string[];
    letter: {
      draft_ref: string;
      tone: string;
      versions: { version_no: number; body: string; author_role: string; created_at: string }[];
    };
    overrides: {
      override_id: string;
      amount_before_gbp: number;
      amount_after_gbp: number;
      justification: string;
      reviewer_role: string;
      created_at: string;
    }[];
  };
  decisions: { decision_id: string; pathway: string; reviewer_role: string; decided_at: string }[];
  dispatch: null | { status: string; notification_ref: string | null; attempt_no: number; dispatched_at: string };
};
