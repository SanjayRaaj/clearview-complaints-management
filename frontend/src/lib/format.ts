/** Display helpers. All pure; unit-tested. */

export const REASON_LABELS: Readonly<Record<string, string>> = {
  vulnerable_customer: "Vulnerable customer (BR-01)",
  vulnerability_undetermined: "Vulnerability could not be determined",
  redress_above_150: "Redress above £150 (BR-02)",
  stp_not_eligible: "Not eligible for straight-through processing",
  evidence_gap: "Evidence gap",
  policy_ambiguous: "Policy outcome ambiguous",
  authority_unresolved: "Approval authority not determined",
  legal_threat: "Legal threat",
  fca_deadline_lt_48h: "Statutory deadline within 48 hours",
  agent_or_tool_failure: "Agent or tool failure",
};

export const AGENT_LABELS: Readonly<Record<string, string>> = {
  "triage-agent": "Triage",
  "evidence-agent": "Evidence",
  "policy-agent": "Policy",
  "draft-agent": "Draft",
};

export const STATUS_TAG: Readonly<Record<string, string>> = {
  Received: "gray",
  Triaged: "cool-gray",
  EvidenceCompiled: "cool-gray",
  PolicyDetermined: "cool-gray",
  Drafted: "cool-gray",
  PendingHumanReview: "blue",
  ExceptionQueue: "red",
  Dispatched: "green",
  Investigations: "purple",
};

export function reasonLabel(code: string): string {
  return REASON_LABELS[code] ?? code;
}

export function agentLabel(id: string): string {
  return AGENT_LABELS[id] ?? id;
}

export function gbp(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "n/a";
  return new Intl.NumberFormat("en-GB", { style: "currency", currency: "GBP" }).format(value);
}

export function pct(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "n/a";
  return `${(value * 100).toFixed(1)}%`;
}

export function ms(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "n/a";
  return value >= 1000 ? `${(value / 1000).toFixed(2)} s` : `${Math.round(value)} ms`;
}

export function when(iso: string | null | undefined): string {
  if (!iso) return "n/a";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "n/a";
  return d.toISOString().replace("T", " ").slice(0, 19) + " UTC";
}

/** Approve is only offered when every review reason has been acknowledged (DR-17); the server re-checks. */
export function canApprove(unacknowledged: readonly string[], status: string): boolean {
  return status === "PendingHumanReview" && unacknowledged.length === 0;
}

/** Re-triage ("Reject recommendation") and escalation need a non-blank reason (DR-13, DR-23). */
export function reasonValid(reason: string): boolean {
  return reason.trim().length > 0 && reason.length <= 500;
}

/** Parses a money input to pence precision; returns null when invalid. */
export function parseAmount(input: string): number | null {
  const trimmed = input.trim();
  if (!/^\d{1,7}(\.\d{1,2})?$/.test(trimmed)) return null;
  const value = Number(trimmed);
  return value <= 1_000_000 ? value : null;
}
