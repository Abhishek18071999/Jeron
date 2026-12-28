"use client";

import { useRef, useState } from "react";
import { Button, Card, Notice } from "@/components/ui";
import { type AgentPanel, type Role, nextAgent } from "@/lib/research-agents";
import { researchStock } from "@/app/stocks/[symbol]/actions";

export function ResearchAgents({ symbol }: { symbol: string }) {
  const [panel, setPanel] = useState<AgentPanel | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [batch, setBatch] = useState(false);
  const stop = useRef(false);

  async function run(selection: Role | "all" | null) {
    if (busy) return;
    setError("");
    stop.current = false;
    setBatch(selection === "all");
    let current = panel;
    let attempted = new Set<Role>();
    try {
      do {
        const role: Role | null = selection === "all" ? nextAgent(current, attempted) : selection;
        if (role === null && selection === "all") break;
        if (role) attempted = new Set([...attempted, role]);
        setBusy(current?.reports.find(r => r.role === role)?.title ?? "Loading evidence");
        const reply = await researchStock(symbol, role);
        if (!reply.ok) {
          setError(reply.error);
          break;
        }
        current = reply.data;
        setPanel(current);
        const completed = current.reports.find(r => r.role === role);
        if (completed?.message || completed?.result?.status === "failed") break;
      } while (selection === "all" && !stop.current);
    } catch {
      setError("Request interrupted. Refresh evidence to check for a saved result before retrying.");
    } finally {
      setBusy("");
      setBatch(false);
    }
  }

  const ready = panel?.writer.ready;
  const pending = nextAgent(panel, new Set());
  return <Card title="AI research agents"
    subtitle="Financial quality, market conditions, company events and ownership, followed by a cross-check.">
    <div className="space-y-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <Button disabled={!!busy} onClick={() => run(null)}>
          {panel ? "Refresh evidence" : "Preview evidence"}
        </Button>
        {ready && pending && <Button variant="primary" disabled={!!busy} onClick={() => run("all")}>
          Run remaining agents
        </Button>}
        {batch && busy && <Button onClick={() => {stop.current=true;setBatch(false);}}>Stop after this call</Button>}
        <span role="status" className="text-muted">{busy ? busy + "…" : ""}</span>
      </div>
      <p className="text-xs text-muted">Preview is free. Running sends the displayed stock facts to the configured model.
        The reviewer also receives accepted analyses. Up to five model generations per batch. Provider retries are possible.
        No holdings, journal notes or local files are included. Charges are estimates. A zero rate may still incur provider fees.</p>
      {error && <Notice tone="bad">{error}</Notice>}
      {panel && <>
        <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted">
          <span>Price date {panel.as_of ?? "unknown"}</span>
          <span>{panel.writer.model ?? "Evidence only"}</span>
          <span>Estimated monthly usage US${Number(panel.writer.budget_spent_usd).toFixed(2)} / US${Number(panel.writer.budget_cap_usd).toFixed(2)}</span>
        </div>
        {panel.stale && <Notice tone="warn">Prices are stale. Check the dates before interpreting the reports.</Notice>}
        {panel.writer.note && <p>{panel.writer.note}</p>}
        {panel.reports.map(r => {
          const result = r.result;
          const ok = result?.status === "ok";
          const status = ok ? "Checked" : result?.status ?? (r.message ? "Unavailable" : "Ready");
          return <section key={r.role} className="space-y-2 border-t border-line pt-3">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="font-semibold">{r.title}</h3>
              <span className={ok ? "text-xs text-good" : "text-xs text-muted"}>{status}</span>
              {ready && !ok && !r.message && <Button className="ml-auto" disabled={!!busy}
                onClick={() => run(r.role)}>{result ? "Retry" : "Run"}</Button>}
            </div>
            <p className="text-xs text-muted">{r.task}</p>
            {r.message && <p>{r.message}</p>}
            {result && !ok && <Notice tone="warn">{result.problems.join(" · ")}</Notice>}
            {ok && result.points.map((p,i) => <div key={i} className="rounded-lg bg-surface-2 p-3">
              <p>{p.text}</p>
              <details className="mt-1 text-xs text-muted">
                <summary className="cursor-pointer">Sources · {p.facts.join(", ")}</summary>
                {r.facts.filter(f=>p.facts.includes(f.id)).map(f=><p className="mt-1" key={f.id}>
                  {f.id} · {f.label} · {f.value} · {f.source} · {f.as_of ?? "undated"}
                </p>)}
              </details>
            </div>)}
            {result && <p className="text-xs text-muted">Saved {result.created_at.slice(0,10)} · {result.model}
              {result.cost_usd != null && " · estimated cost US$" + Number(result.cost_usd).toFixed(4)}</p>}
            {!!r.facts.length && <details className="text-xs">
              <summary className="cursor-pointer text-muted">All evidence ({r.facts.length})</summary>
              {r.facts.map(f=><p key={f.id} className="mt-2 break-words">
                <strong>{f.id} · {f.label}</strong> {f.value}
                <span className="block text-muted">{f.source} · {f.as_of ?? "undated"} · {f.kind}</span>
              </p>)}
            </details>}
          </section>;
        })}
        <p className="text-xs text-muted">Checks cover citations, numbers and advice language. Verify the interpretation against the sources.
          All roles use the same model. Unchanged accepted results are reused.</p>
      </>}
    </div>
  </Card>;
}
