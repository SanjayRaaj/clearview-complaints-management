"use client";

import { InlineNotification, SkeletonText, Tag } from "@carbon/react";
import type { ReactNode } from "react";

import { STATUS_TAG, reasonLabel } from "@/lib/format";

export function Loading({ loading }: { loading: boolean }): ReactNode {
  return loading ? <SkeletonText paragraph lineCount={3} /> : null;
}

export function ErrorNote({ message }: { message: string | null }): ReactNode {
  return message ? (
    <InlineNotification kind="error" title="Error" subtitle={message} hideCloseButton lowContrast />
  ) : null;
}

export function StatusTag({ status }: { status: string }): ReactNode {
  // The tag type is chosen from a fixed map; the visible text is the status itself (not colour alone).
  const type = (STATUS_TAG[status] ?? "gray") as "gray";
  return <Tag type={type}>{status}</Tag>;
}

export function ReasonTags({ reasons }: { reasons: readonly string[] }): ReactNode {
  if (reasons.length === 0) return <span className="tile-note">None</span>;
  return (
    <span className="tags">
      {reasons.map((r) => (
        <Tag key={r} type="magenta" size="sm">
          {reasonLabel(r)}
        </Tag>
      ))}
    </span>
  );
}

export function FlagTags({
  vulnerable,
  legal,
  deadline,
  vulnerability,
}: {
  vulnerable: boolean | null;
  legal: boolean | null;
  deadline: boolean | null;
  vulnerability: string | null;
}): ReactNode {
  const out: ReactNode[] = [];
  if (vulnerable) out.push(<Tag key="v" type="red" size="sm">Vulnerable</Tag>);
  if (vulnerability === "unknown") out.push(<Tag key="u" type="warm-gray" size="sm">Vulnerability unknown</Tag>);
  if (legal) out.push(<Tag key="l" type="purple" size="sm">Legal threat</Tag>);
  if (deadline) out.push(<Tag key="d" type="teal" size="sm">Deadline &lt; 48 h</Tag>);
  return out.length ? <span className="tags">{out}</span> : <span className="tile-note">None</span>;
}
