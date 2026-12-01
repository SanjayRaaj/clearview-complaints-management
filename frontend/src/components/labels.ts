import { agentLabel } from "@/lib/format";

export function agentLabelOrNone(id: string | null): string {
  return id ? agentLabel(id) : "n/a";
}
