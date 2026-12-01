"use client";

import { Button, ClickableTile, InlineNotification, StructuredListBody, StructuredListCell, StructuredListRow, StructuredListWrapper, Tag, Tile } from "@carbon/react";
import Link from "next/link";
import { useState, type ReactNode } from "react";

import { ErrorNote, Loading } from "@/components/common";
import { api, useLoad, type Alert, type Kpis } from "@/lib/api";
import { gbp, pct, reasonLabel, when } from "@/lib/format";

const KPI_ORDER = [
  ["total_active", "Total active", (v: number) => String(v)],
  ["in_flight", "In flight", (v: number) => String(v)],
  ["p1_breach_risk", "P1 breach risk", (v: number) => String(v)],
  ["avg_redress_gbp", "Average redress", (v: number) => gbp(v)],
  ["stp_rate", "STP eligibility rate", (v: number) => pct(v)],
] as const;

const ALERT_LABEL: Readonly<Record<string, string>> = {
  vulnerable: "Vulnerable customer",
  vulnerability_undetermined: "Vulnerability undetermined",
  legal_threat: "Legal threat",
  fca_deadline_lt_48h: "Deadline within 48 h",
};

export default function DashboardPage(): ReactNode {
  const kpis = useLoad(() => api<Kpis>("GET", "/kpis"), []);
  const alerts = useLoad(() => api<{ items: Alert[] }>("GET", "/alerts", undefined, { state: "open" }), []);
  const [actionError, setActionError] = useState<string | null>(null);

  async function acknowledge(id: string): Promise<void> {
    setActionError(null);
    try {
      await api("POST", `/alerts/${id}/acknowledge`, {});
      alerts.reload();
    } catch {
      setActionError("Could not acknowledge the alert. Only analyst, lead and manager roles can.");
    }
  }

  return (
    <div className="page">
      <h1>Monitoring dashboard</h1>
      <ErrorNote message={kpis.error} />
      <Loading loading={kpis.loading && !kpis.data} />
      {kpis.data ? (
        <>
          <div className="grid-kpi">
            {KPI_ORDER.map(([key, label, fmt]) => {
              const k = kpis.data?.kpis[key];
              return (
                <Tile key={key} aria-label={label}>
                  <div>{label}</div>
                  <p className="tile-value">{k ? fmt(k.value) : "n/a"}</p>
                  <div className="tile-note">{k?.definition} (DEMO definition)</div>
                </Tile>
              );
            })}
          </div>
          <p className="tile-note">
            As of {when(kpis.data.as_of)}. STP rate counts eligibility only ({kpis.data.stp_runs.eligible} of{" "}
            {kpis.data.stp_runs.total} runs); nothing is dispatched automatically.
          </p>
        </>
      ) : null}

      <section className="panel" aria-labelledby="alerts-h" style={{ marginTop: "1.5rem" }}>
        <h2 id="alerts-h">Guardrail alerts ({alerts.data?.items.length ?? 0} open)</h2>
        <ErrorNote message={alerts.error ?? actionError} />
        <Loading loading={alerts.loading && !alerts.data} />
        {alerts.data && alerts.data.items.length === 0 ? <p>No open alerts.</p> : null}
        {alerts.data && alerts.data.items.length > 0 ? (
          <StructuredListWrapper isCondensed aria-label="Open guardrail alerts">
            <StructuredListBody>
              {alerts.data.items.slice(0, 50).map((a) => (
                <StructuredListRow key={a.alert_id}>
                  <StructuredListCell>
                    <Tag type={a.alert_type === "vulnerable" ? "red" : "purple"} size="sm">
                      {ALERT_LABEL[a.alert_type] ?? reasonLabel(a.alert_type)}
                    </Tag>
                  </StructuredListCell>
                  <StructuredListCell>
                    <Link href={`/complaints/${a.complaint_id}`}>{a.complaint_id}</Link>
                  </StructuredListCell>
                  <StructuredListCell>{when(a.raised_at)}</StructuredListCell>
                  <StructuredListCell>
                    <Button kind="ghost" size="sm" onClick={() => void acknowledge(a.alert_id)}>
                      Acknowledge
                    </Button>
                  </StructuredListCell>
                </StructuredListRow>
              ))}
            </StructuredListBody>
          </StructuredListWrapper>
        ) : null}
        {alerts.data && alerts.data.items.length > 50 ? (
          <InlineNotification
            kind="info"
            title="Showing 50"
            subtitle="More alerts are open; acknowledge some to see the rest."
            hideCloseButton
            lowContrast
          />
        ) : null}
      </section>

      <div className="row" style={{ marginTop: "1.5rem" }}>
        <ClickableTile href="/complaints">Open the complaints table</ClickableTile>
        <ClickableTile href="/monitor">Open the agent execution monitor</ClickableTile>
      </div>
    </div>
  );
}
