"use client";

import {
  Button,
  Dropdown,
  Pagination,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@carbon/react";
import Link from "next/link";
import { useState, type ReactNode } from "react";

import { ErrorNote, FlagTags, Loading, StatusTag } from "@/components/common";
import { api, useLoad, type ComplaintList } from "@/lib/api";
import { gbp, when } from "@/lib/format";

const ANY = "Any";
const FILTERS = {
  status: ["Received", "Triaged", "EvidenceCompiled", "PolicyDetermined", "Drafted", "PendingHumanReview", "ExceptionQueue", "Dispatched", "Investigations"],
  priority: ["P1", "P2", "P3"],
  channel: ["Branch", "Call Centre", "Mobile App", "Email", "Social Media"],
  sentiment_band: ["negative", "neutral", "positive"],
  vulnerability: ["vulnerable", "not_vulnerable", "unknown"],
} as const;
type FilterKey = keyof typeof FILTERS;
const LABEL: Record<FilterKey, string> = {
  status: "Status",
  priority: "Priority",
  channel: "Channel",
  sentiment_band: "Sentiment",
  vulnerability: "Vulnerability",
};
const SORTABLE = [
  ["complaint_id", "Complaint"],
  ["received_at", "Received"],
  ["priority", "Priority"],
  ["status", "Status"],
] as const;

export default function ComplaintsPage(): ReactNode {
  const [filters, setFilters] = useState<Record<FilterKey, string>>({
    status: ANY,
    priority: ANY,
    channel: ANY,
    sentiment_band: ANY,
    vulnerability: ANY,
  });
  const [sort, setSort] = useState<string>("received_at");
  const [order, setOrder] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);

  const query: Record<string, string | number | undefined> = { sort, order, page, page_size: pageSize };
  for (const key of Object.keys(FILTERS) as FilterKey[]) {
    if (filters[key] !== ANY) query[key] = filters[key];
  }
  const list = useLoad(
    () => api<ComplaintList>("GET", "/complaints", undefined, query),
    [JSON.stringify(query)],
  );

  function setFilter(key: FilterKey, value: string): void {
    setFilters((f) => ({ ...f, [key]: value }));
    setPage(1);
  }
  function toggleSort(column: string): void {
    if (sort === column) setOrder((o) => (o === "asc" ? "desc" : "asc"));
    else {
      setSort(column);
      setOrder("asc");
    }
    setPage(1);
  }
  function clear(): void {
    setFilters({ status: ANY, priority: ANY, channel: ANY, sentiment_band: ANY, vulnerability: ANY });
    setPage(1);
  }

  return (
    <div className="page">
      <h1>Complaints</h1>
      <div className="row" role="group" aria-label="Filters">
        {(Object.keys(FILTERS) as FilterKey[]).map((key) => (
          <Dropdown
            key={key}
            id={`f-${key}`}
            titleText={LABEL[key]}
            label={LABEL[key]}
            size="sm"
            items={[ANY, ...FILTERS[key]]}
            selectedItem={filters[key]}
            itemToString={(item: string | null) => item ?? ""}
            onChange={({ selectedItem }: { selectedItem?: string | null }) => setFilter(key, selectedItem ?? ANY)}
          />
        ))}
        <Button kind="tertiary" size="sm" onClick={clear}>
          Clear filters
        </Button>
      </div>
      <ErrorNote message={list.error} />
      <Loading loading={list.loading && !list.data} />
      {list.data ? (
        <>
          <Table size="md" aria-label="Complaints">
            <TableHead>
              <TableRow>
                {SORTABLE.map(([col, label]) => (
                  <TableHeader
                    key={col}
                    isSortable
                    isSortHeader={sort === col}
                    sortDirection={sort === col ? (order === "asc" ? "ASC" : "DESC") : "NONE"}
                    onClick={() => toggleSort(col)}
                  >
                    {label}
                  </TableHeader>
                ))}
                <TableHeader>Channel</TableHeader>
                <TableHeader>Category</TableHeader>
                <TableHeader>Sentiment</TableHeader>
                <TableHeader>Flags</TableHeader>
                <TableHeader>Redress</TableHeader>
              </TableRow>
            </TableHead>
            <TableBody>
              {list.data.items.map((c) => (
                <TableRow key={c.complaint_id}>
                  <TableCell>
                    <Link href={`/complaints/${c.complaint_id}`}>{c.complaint_id}</Link>
                  </TableCell>
                  <TableCell>{when(c.received_at)}</TableCell>
                  <TableCell>{c.priority ?? "n/a"}</TableCell>
                  <TableCell>
                    <StatusTag status={c.status} />
                  </TableCell>
                  <TableCell>{c.channel}</TableCell>
                  <TableCell>{c.category ?? "n/a"}</TableCell>
                  <TableCell>{c.sentiment_band ?? "n/a"}</TableCell>
                  <TableCell>
                    <FlagTags
                      vulnerable={c.flag_vulnerable}
                      legal={c.flag_legal_threat}
                      deadline={c.flag_fca_deadline_lt_48h}
                      vulnerability={c.vulnerability_status}
                    />
                  </TableCell>
                  <TableCell>
                    {c.redress_amount_gbp === null ? "n/a" : gbp(Number(c.redress_amount_gbp))}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {list.data.items.length === 0 ? <p>No complaints match these filters.</p> : null}
          <Pagination
            page={page}
            pageSize={pageSize}
            pageSizes={[10, 25, 50, 100]}
            totalItems={list.data.total}
            onChange={({ page: p, pageSize: s }: { page: number; pageSize: number }) => {
              setPage(p);
              setPageSize(s);
            }}
          />
        </>
      ) : null}
    </div>
  );
}
