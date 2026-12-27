"use client";

import { useSyncExternalStore, useState } from "react";
import type { FundQuarter } from "@/lib/api";
import { delivery, validGoal, type Commitment } from "@/lib/commitments";

function subscribe(update: () => void) {
  window.addEventListener("storage",update);
  window.addEventListener("jeron-goals",update);
  return () => {
    window.removeEventListener("storage",update);
    window.removeEventListener("jeron-goals",update);
  };
}

function read(key:string) {
  try { return localStorage.getItem(key) ?? "[]"; } catch { return ""; }
}

export function Commitments({ticker,quarters}:{ticker:string;quarters:FundQuarter[]}) {
  const key = "jeron:in:guidance:v1:" + ticker;
  const saved = useSyncExternalStore(subscribe,() => read(key),() => "[]");
  const [error,show] = useState("");
  let goals: Commitment[];
  try {
    goals = JSON.parse(saved);
    if (!Array.isArray(goals) || !goals.every(validGoal)) throw new Error();
  } catch {
    return <p className="text-warn">Saved targets are unreadable in this browser.</p>;
  }
  function store(next: Commitment[]) {
    try {
      if (saved !== read(key)) throw new Error();
      localStorage.setItem(key,JSON.stringify(next));
      window.dispatchEvent(new Event("jeron-goals"));
      show("");
      return true;
    } catch {
      show("Could not save. Check browser storage or reload and try again.");
      return false;
    }
  }
  const field = "mt-1 block w-full min-w-0 rounded border border-line bg-surface p-2";
  return <details className="rounded-xl border border-line bg-surface p-4 text-sm">
    <summary className="cursor-pointer font-medium">Management targets · {goals.length} recorded</summary>
    <p className="my-3 text-xs text-muted">Enter a quarterly minimum from a dated company statement. Saved only in this browser.
      Results use the latest available matching filing in the displayed history. Verify the metric and scope before comparing.</p>
    {goals.map((g,i) => {
      const r = delivery(g,quarters);
      return <div className="mb-3 border-b border-line pb-3" key={i}>
        <p className="break-words">{g.announced} · {g.source}</p>
        <p>{g.quarter} · {g.consolidated ? "Consolidated" : "Standalone"} {g.metric === "revenue" ? "revenue" : "net profit"} ≥ ₹{g.minimum} cr</p>
        <p>{r ? (r.met ? "Met" : "Below target") + " · ₹" + r.actual.toLocaleString("en-IN",{maximumFractionDigits:3}) + " cr filed " + r.filed : "Matching result unavailable"}</p>
        <button className="mt-1 text-xs underline" onClick={() => {
          if (window.confirm("Remove this recorded target?")) store(goals.filter((_,j) => j !== i));
        }}>Remove</button>
      </div>;
    })}
    <form className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3" onSubmit={event => {
      event.preventDefault();
      const form = event.currentTarget;
      const data = new FormData(form);
      const goal: Commitment = { source:String(data.get("source")).trim(), announced:String(data.get("date")),
        quarter:String(data.get("end")), consolidated:data.get("scope")==="group",
        metric:data.get("metric")==="revenue" ? "revenue" : "net_profit", minimum:Number(data.get("minimum")) };
      if (!validGoal(goal)) return show("Provide a source and a regular quarter end on or after the announcement.");
      if (goals.some(g => JSON.stringify(goal) === JSON.stringify(g))) return show("Already recorded.");
      if (store([goal,...goals])) form.reset();
    }}>
      <label>Source or reference<input name="source" required maxLength={250} className={field} /></label>
      <label>Announcement date<input type="date" name="date" required className={field} /></label>
      <label>Quarter end<input type="date" name="end" required className={field} /></label>
      <label>Reporting basis<select className={field} name="scope"><option value="group">Consolidated</option><option>Standalone</option></select></label>
      <label>Metric<select className={field} name="metric"><option value="revenue">Revenue</option><option>Net profit</option></select></label>
      <label>Minimum (₹ crore)<input required type="number" step="any" name="minimum" className={field} /></label>
      <button className="rounded border border-line p-2 font-medium hover:bg-surface-2">Save target</button>
      {error && <p role="alert" className="text-warn">{error}</p>}
    </form>
  </details>;
}
