"use client";

import {
  Accordion,
  AccordionItem,
  StructuredListBody,
  StructuredListCell,
  StructuredListHead,
  StructuredListRow,
  StructuredListWrapper,
  Tag,
  Tile,
} from "@carbon/react";
import Link from "next/link";
import { useState, type ReactNode } from "react";

import { ErrorNote, Loading, StatusTag } from "@/components/common";
import { api, useLoad, type Handoff, type McpCall, type Monitor, type RunDetail } from "@/lib/api";
import { agentLabel, ms, pct, when } from "@/lib/format";

const FLOW = ["triage-agent", "evidence-agent", "policy-agent", "draft-agent"] as const;

export default function MonitorPage(): ReactNode {
  const mon = useLoad(() => api<Monitor>("GET", "/monitor/agents"), []);
  const [runId, setRunId] = useState<string | null>(null);

  return (
    <div className="page">
      <h1>Agent execution monitor</h1>
      <p className="tile-note">Exactly four agents run in sequence: Triage, Evidence, Policy, Draft. Draft hands off to human review only.</p>
      <ErrorNote message={mon.error} />
      <Loading loading={mon.loading && !mon.data} />
      {mon.data ? (
        <>
          <div className="grid-kpi">
            {FLOW.map((id, i) => {
              const a = mon.data?.agents.find((x) => x.agent_id === id);
              return (
                <Tile key={id} aria-label={agentLabel(id)}>
                  <div>
                    {i + 1}. {agentLabel(id)}
                  </div>
                  <p className="tile-value">{a?.total ?? 0}</p>
                  <div className="tile-note">
                    completed {a?.completed ?? 0} · with gaps {a?.completed_with_gaps ?? 0} · failed {a?.failed ?? 0} · running {a?.running ?? 0}
                  </div>
                  <div className="tile-note">
                    avg {ms(a?.avg_latency_ms)} · avg confidence {pct(a?.avg_confidence)} (DEMO scale)
                  </div>
                </Tile>
              );
            })}
          </div>

          <section className="panel" aria-labelledby="tools-h">
            <h2 id="tools-h">MCP tool calls</h2>
            <StructuredListWrapper isCondensed aria-label="MCP tool usage">
              <StructuredListHead>
                <StructuredListRow head>
                  <StructuredListCell head>Tool</StructuredListCell>
                  <StructuredListCell head>Calls</StructuredListCell>
                  <StructuredListCell head>Errors</StructuredListCell>
                </StructuredListRow>
              </StructuredListHead>
              <StructuredListBody>
                {mon.data.mcp_tools.map((t) => (
                  <StructuredListRow key={t.tool}>
                    <StructuredListCell className="mono">{t.tool}</StructuredListCell>
                    <StructuredListCell>{t.calls}</StructuredListCell>
                    <StructuredListCell>{t.errors}</StructuredListCell>
                  </StructuredListRow>
                ))}
              </StructuredListBody>
            </StructuredListWrapper>
          </section>

          <section className="panel" aria-labelledby="runs-h" style={{ marginTop: "1.5rem" }}>
            <h2 id="runs-h">Recent pipeline runs</h2>
            <StructuredListWrapper isCondensed aria-label="Recent pipeline runs">
              <StructuredListHead>
                <StructuredListRow head>
                  <StructuredListCell head>Complaint</StructuredListCell>
                  <StructuredListCell head>Attempt</StructuredListCell>
                  <StructuredListCell head>Status</StructuredListCell>
                  <StructuredListCell head>Started</StructuredListCell>
                  <StructuredListCell head>Total</StructuredListCell>
                  <StructuredListCell head>Details</StructuredListCell>
                </StructuredListRow>
              </StructuredListHead>
              <StructuredListBody>
                {mon.data.recent_runs.map((r) => (
                  <StructuredListRow key={r.run_id}>
                    <StructuredListCell>
                      <Link href={`/complaints/${r.complaint_id}`}>{r.complaint_id}</Link>
                    </StructuredListCell>
                    <StructuredListCell>{r.attempt_no}</StructuredListCell>
                    <StructuredListCell>
                      <Tag type={r.status === "failed" ? "red" : r.status === "running" ? "blue" : "green"} size="sm">
                        {r.status}
                      </Tag>
                    </StructuredListCell>
                    <StructuredListCell>{when(r.started_at)}</StructuredListCell>
                    <StructuredListCell>{ms(r.total_ms)}</StructuredListCell>
                    <StructuredListCell>
                      <button type="button" className="cds--link" onClick={() => setRunId(r.run_id === runId ? null : r.run_id)}>
                        {r.run_id === runId ? "Hide" : "Show"}
                      </button>
                    </StructuredListCell>
                  </StructuredListRow>
                ))}
              </StructuredListBody>
            </StructuredListWrapper>
            {mon.data.recent_runs.length === 0 ? <p>No runs yet.</p> : null}
          </section>
          {runId ? <RunDetails runId={runId} /> : null}
        </>
      ) : null}
    </div>
  );
}

function RunDetails({ runId }: { runId: string }): ReactNode {
  const run = useLoad(() => api<RunDetail>("GET", `/runs/${runId}`), [runId]);
  const hand = useLoad(() => api<{ handoffs: Handoff[] }>("GET", `/runs/${runId}/handoffs`), [runId]);
  const calls = useLoad(() => api<{ calls: McpCall[] }>("GET", `/runs/${runId}/mcp-calls`), [runId]);
  return (
    <section className="panel" aria-labelledby="rd-h" style={{ marginTop: "1.5rem" }}>
      <h2 id="rd-h">Run {runId.slice(0, 8)}</h2>
      <ErrorNote message={run.error ?? hand.error ?? calls.error} />
      <Loading loading={run.loading && !run.data} />
      {run.data ? (
        <>
          <p className="tile-note">
            Correlation <span className="mono">{run.data.correlation_id}</span> · end to end {ms(run.data.total_latency_ms)}
          </p>
          <ol>
            {run.data.agents.map((a) => (
              <li key={a.agent_run_id}>
                {agentLabel(a.agent_id)}: <StatusTag status={a.status} /> latency {ms(a.latency_ms)}
              </li>
            ))}
          </ol>
        </>
      ) : null}
      <Accordion>
        {(hand.data?.handoffs ?? []).map((h) => (
          <AccordionItem key={h.handoff_id} title={`Handoff: ${h.schema_name} (${h.valid ? "valid" : "invalid"})`}>
            <pre className="mono" style={{ whiteSpace: "pre-wrap" }}>{JSON.stringify(h.payload, null, 2)}</pre>
          </AccordionItem>
        ))}
        <AccordionItem title={`MCP calls (${calls.data?.calls.length ?? 0})`}>
          <StructuredListWrapper isCondensed aria-label="MCP calls for this run">
            <StructuredListBody>
              {(calls.data?.calls ?? []).map((c) => (
                <StructuredListRow key={c.call_ref}>
                  <StructuredListCell className="mono">{c.call_ref}</StructuredListCell>
                  <StructuredListCell>{c.caller}</StructuredListCell>
                  <StructuredListCell className="mono">{c.tool}</StructuredListCell>
                  <StructuredListCell>{c.status}{c.error_code ? ` (${c.error_code})` : ""}</StructuredListCell>
                  <StructuredListCell>{ms(c.latency_ms)}</StructuredListCell>
                </StructuredListRow>
              ))}
            </StructuredListBody>
          </StructuredListWrapper>
        </AccordionItem>
      </Accordion>
    </section>
  );
}
