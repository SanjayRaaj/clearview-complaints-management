"use client";

import { Button, StructuredListBody, StructuredListCell, StructuredListHead, StructuredListRow, StructuredListWrapper, Tag } from "@carbon/react";
import Link from "next/link";
import { useState, type ReactNode } from "react";

import { ErrorNote, Loading } from "@/components/common";
import { agentLabelOrNone } from "@/components/labels";
import { ApiError, api, useLoad, type ExceptionRow } from "@/lib/api";
import { when } from "@/lib/format";

const CODE_NOTE: Readonly<Record<string, string>> = {
  schema_invalid: "An agent produced output that failed its contract; nothing was passed on.",
  priority_undetermined: "No priority criterion could be retrieved; priority was not guessed.",
  grounding_unavailable: "No policy grounding could be retrieved; no outcome was invented.",
  audit_write_failed: "The audit record could not be written, so the pipeline stopped.",
  mcp_unavailable: "A required tool did not respond after one retry.",
  orchestrator_error: "An internal error occurred; details are in the server log only.",
};

export default function ExceptionsPage(): ReactNode {
  const [state, setState] = useState<"open" | "returned_to_review" | "closed">("open");
  const list = useLoad(() => api<{ items: ExceptionRow[] }>("GET", "/exceptions", undefined, { state }), [state]);
  const [error, setError] = useState<string | null>(null);

  async function returnToReview(id: string): Promise<void> {
    setError(null);
    try {
      await api("POST", `/exceptions/${id}/return-to-review`, {});
      list.reload();
    } catch (e) {
      setError(e instanceof ApiError && e.status === 409 ? "This exception cannot be returned." : "Could not return the case to review.");
    }
  }

  return (
    <div className="page">
      <h1>Exception queue</h1>
      <p className="tile-note">Failed cases are never dispatched. Returning a case puts it in front of a human reviewer.</p>
      <div className="row" role="group" aria-label="State">
        {(["open", "returned_to_review", "closed"] as const).map((s) => (
          <Button key={s} size="sm" kind={state === s ? "primary" : "tertiary"} onClick={() => setState(s)}>
            {s.replaceAll("_", " ")}
          </Button>
        ))}
      </div>
      <ErrorNote message={list.error ?? error} />
      <Loading loading={list.loading && !list.data} />
      {list.data && list.data.items.length === 0 ? <p>No {state.replaceAll("_", " ")} exceptions.</p> : null}
      {list.data && list.data.items.length > 0 ? (
        <StructuredListWrapper aria-label="Exceptions">
          <StructuredListHead>
            <StructuredListRow head>
              <StructuredListCell head>Complaint</StructuredListCell>
              <StructuredListCell head>Code</StructuredListCell>
              <StructuredListCell head>Agent</StructuredListCell>
              <StructuredListCell head>Raised</StructuredListCell>
              <StructuredListCell head>Action</StructuredListCell>
            </StructuredListRow>
          </StructuredListHead>
          <StructuredListBody>
            {list.data.items.map((x) => (
              <StructuredListRow key={x.exception_id}>
                <StructuredListCell>
                  <Link href={`/complaints/${x.complaint_id}`}>{x.complaint_id}</Link>
                </StructuredListCell>
                <StructuredListCell>
                  <Tag type="red" size="sm">{x.code}</Tag>
                  <div className="tile-note">{CODE_NOTE[x.code] ?? ""}</div>
                </StructuredListCell>
                <StructuredListCell>{agentLabelOrNone(x.agent_id)}</StructuredListCell>
                <StructuredListCell>{when(x.created_at)}</StructuredListCell>
                <StructuredListCell>
                  {x.state === "open" ? (
                    <Button size="sm" kind="tertiary" onClick={() => void returnToReview(x.exception_id)}>
                      Return to review
                    </Button>
                  ) : (
                    x.state.replaceAll("_", " ")
                  )}
                </StructuredListCell>
              </StructuredListRow>
            ))}
          </StructuredListBody>
        </StructuredListWrapper>
      ) : null}
    </div>
  );
}
