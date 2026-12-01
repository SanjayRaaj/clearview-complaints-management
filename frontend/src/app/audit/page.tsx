"use client";

import { Button, StructuredListBody, StructuredListCell, StructuredListHead, StructuredListRow, StructuredListWrapper, Tag, TextInput } from "@carbon/react";
import { useState, type ReactNode } from "react";

import { ErrorNote, Loading } from "@/components/common";
import { api, useLoad, type AuditRow } from "@/lib/api";
import { when } from "@/lib/format";

const PAGE = 50;

export default function AuditPage(): ReactNode {
  const [complaint, setComplaint] = useState("");
  const [applied, setApplied] = useState("");
  const [offset, setOffset] = useState(0);
  const valid = complaint === "" || /^CMP-\d{4}$/.test(complaint);

  const list = useLoad(
    () => api<{ items: AuditRow[] }>("GET", "/audit", undefined, { complaint_id: applied || undefined, limit: PAGE, offset }),
    [applied, offset],
  );
  const verify = useLoad(() => api<{ ok: boolean; checked: number; first_bad_seq: number | null }>("GET", "/audit/verify"), []);

  return (
    <div className="page">
      <h1>Audit trail</h1>
      <p className="tile-note">
        Append-only and hash-chained. Entries hold references and fixed-vocabulary notes, never complaint text. Tail truncation is not detectable without an external anchor (known DEMO limitation).
      </p>
      <ErrorNote message={verify.error} />
      {verify.data ? (
        <div>
          Chain check:{" "}
          <Tag type={verify.data.ok ? "green" : "red"}>{verify.data.ok ? "OK" : `broken at seq ${verify.data.first_bad_seq}`}</Tag>{" "}
          <span className="tile-note">{verify.data.checked} entries checked</span>
        </div>
      ) : null}
      <form
        className="row"
        onSubmit={(e) => {
          e.preventDefault();
          if (valid) {
            setOffset(0);
            setApplied(complaint);
          }
        }}
      >
        <TextInput
          id="complaint-filter"
          labelText="Filter by complaint (CMP-0000)"
          value={complaint}
          size="sm"
          invalid={!valid}
          invalidText="Use the form CMP-0001."
          onChange={(e) => setComplaint(e.target.value.trim().toUpperCase())}
        />
        <Button type="submit" size="sm" disabled={!valid}>
          Apply
        </Button>
      </form>
      <ErrorNote message={list.error} />
      <Loading loading={list.loading && !list.data} />
      {list.data && list.data.items.length === 0 ? <p>No audit entries.</p> : null}
      {list.data && list.data.items.length > 0 ? (
        <StructuredListWrapper isCondensed aria-label="Audit entries" className="audit-list">
          <StructuredListHead className="audit-list-head">
            <StructuredListRow head>
              <StructuredListCell head>Seq</StructuredListCell>
              <StructuredListCell head>When</StructuredListCell>
              <StructuredListCell head>Actor</StructuredListCell>
              <StructuredListCell head>Event</StructuredListCell>
              <StructuredListCell head>Complaint</StructuredListCell>
              <StructuredListCell head>Note</StructuredListCell>
              <StructuredListCell head>Hash</StructuredListCell>
            </StructuredListRow>
          </StructuredListHead>
          <StructuredListBody>
            {list.data.items.map((a) => (
              <StructuredListRow key={a.seq} className="audit-list-row">
                <StructuredListCell data-label="Seq" className="audit-cell audit-cell--seq">{a.seq}</StructuredListCell>
                <StructuredListCell data-label="When" className="audit-cell audit-cell--when">{when(a.created_at)}</StructuredListCell>
                <StructuredListCell data-label="Actor" className="audit-cell audit-cell--actor">{a.actor}</StructuredListCell>
                <StructuredListCell data-label="Event" className="audit-cell audit-cell--event mono">{a.event_type}</StructuredListCell>
                <StructuredListCell data-label="Complaint" className="audit-cell audit-cell--complaint">{a.complaint_id ?? "n/a"}</StructuredListCell>
                <StructuredListCell data-label="Note" className="audit-cell audit-cell--note">{a.note ?? ""}</StructuredListCell>
                <StructuredListCell data-label="Hash" className="audit-cell audit-cell--hash mono">{a.hash.slice(0, 12)}</StructuredListCell>
              </StructuredListRow>
            ))}
          </StructuredListBody>
        </StructuredListWrapper>
      ) : null}
      <div className="row" style={{ marginTop: "1rem" }}>
        <Button size="sm" kind="tertiary" disabled={offset === 0} onClick={() => setOffset((o) => Math.max(0, o - PAGE))}>
          Newer
        </Button>
        <Button size="sm" kind="tertiary" disabled={(list.data?.items.length ?? 0) < PAGE} onClick={() => setOffset((o) => o + PAGE)}>
          Older
        </Button>
      </div>
    </div>
  );
}
