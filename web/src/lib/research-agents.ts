import type { BriefFact, ExplainView, Narration } from "./api.ts";

export type Role = "financial" | "market" | "events" | "ownership" | "review";

export type AgentPanel = {
  symbol: string;
  as_of: string | null;
  stale: boolean;
  writer: ExplainView["writer"];
  reports: {
    role: Role;
    title: string;
    task: string;
    facts: BriefFact[];
    result: Narration | null;
    message: string | null;
    fresh: boolean;
  }[];
};

// A batch never automatically retries rejected or failed responses.
type Queue = {
  writer: { ready: boolean };
  reports: { role: Role; facts: readonly unknown[]; message?: string | null; result?: object | null }[];
};
export function nextAgent(panel: Queue | null, attempted: ReadonlySet<Role>): Role | null {
  if (!panel?.writer.ready) return null;
  return panel.reports.find(r => !r.message && !r.result && r.facts.length &&
    !attempted.has(r.role))?.role ?? null;
}
