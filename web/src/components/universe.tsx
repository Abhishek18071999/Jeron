"use client";

import { useState } from "react";
import Link from "next/link";
import { category, selectRows, type Candidate } from "@/lib/universe";

const percent = (v:number|null) => v === null ? "—" : (100*v).toFixed(1)+"%";
const field = "min-w-0 w-full rounded-md border border-line bg-surface p-2 mt-1";
const size = 30;

export function Universe({rows,day}:{rows:Candidate[]; day:string}) {
  const [group,setGroup] = useState("");
  const [sector,setSector] = useState("");
  const [search,setSearch] = useState("");
  const [lead,setLead] = useState(false);
  const [page,setPage] = useState(0);
  const groups = ["Growing","Warnings","Incomplete","Other"];
  const industries = [...new Set(rows.flatMap(r => r.sector ? [r.sector] : []))].sort();
  const list = selectRows(rows,group,sector,search,lead);
  const start = page*size;
  return <section className="space-y-4 rounded-xl border border-line bg-surface p-4 text-sm">
    <div className="flex flex-wrap justify-between gap-2">
      <h2 className="font-semibold">{rows.length} stocks · scan and filings through {day}</h2>
      <Link href="/research?growth=1" className="underline">Watchlist and ownership →</Link>
    </div>
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
      {["",...groups].map(g => <button key={g} aria-pressed={group===g}
        className={"rounded-lg border p-3 text-left "+(group===g?"border-accent bg-accent-bg":"border-line")}
        onClick={() => {setGroup(g);setPage(0);}}>
        {g || "All stocks"}<span className="block text-xl font-semibold tabular-nums">
          {g ? rows.filter(r => category(r)===g).length : rows.length}
        </span></button>)}
    </div>
    <p className="text-xs text-muted">Growing means positive trailing sales and EPS growth versus the previous year, with no flagged warning.
      Eight consecutive quarters on one reporting basis are required. Warnings take priority. Cash coverage is shown separately.</p>
    <div className="grid items-end gap-3 sm:grid-cols-3">
      <label>Ticker<input type="search" className={field} value={search} onChange={e=>{setSearch(e.target.value);setPage(0);}} /></label>
      <label>Industry<select className={field} value={sector} onChange={e=>{setSector(e.target.value);setPage(0);}}>
        <option value="">All industries</option>{industries.map(s=><option key={s}>{s}</option>)}</select></label>
      <label className="flex items-center gap-2 pb-2"><input type="checkbox" checked={lead}
        onChange={e=>{setLead(e.target.checked);setPage(0);}} />Sales growth above peer median</label>
    </div>
    <div className="flex items-center justify-between gap-3" aria-live="polite">
      <span>{list.length ? (start+1)+"–"+Math.min(start+size,list.length)+" of "+list.length : "No stocks meet these filters"}</span>
      <div className="flex gap-4"><button disabled={!page} className="disabled:opacity-40" onClick={()=>setPage(page-1)}>← Previous</button>
        <button disabled={start+size>=list.length} className="disabled:opacity-40" onClick={()=>setPage(page+1)}>Next →</button></div>
    </div>
    {list.length>0 && <div className="overflow-x-auto"><table className="w-full whitespace-nowrap text-right text-xs tabular-nums">
      <thead><tr>{["Stock / industry","Quarter","Sales YoY","Peer median","EPS YoY","Margin Δ","ROE","Debt/equity","Cash / profit","Status"].map(h=>
        <th className="p-2 first:text-left last:text-left" key={h}>{h}</th>)}</tr></thead>
      <tbody>{list.slice(start,start+size).map(r=><tr className="border-t border-line [&>td]:p-2" key={r.symbol}>
        <td className="text-left"><Link href={"/stocks/"+encodeURIComponent(r.symbol)} className="font-semibold underline">{r.symbol}</Link>
          <span className="block text-muted">{r.sector ?? "Unclassified"}</span></td>
        <td>{r.period ?? "—"}</td><td>{percent(r.sales)}</td>
        <td>{percent(r.median_sales)}{r.median_sales !== null && <span className="block text-muted">{r.peers} peers</span>}</td>
        <td>{percent(r.earnings)}</td><td>{r.margin_change===null?"—":r.margin_change.toFixed(1)+" pp"}</td>
        <td>{percent(r.roe)}</td><td>{r.leverage===null?"—":r.leverage.toFixed(2)+"×"}</td>
        <td>{percent(r.conversion)}<span className="block text-muted">{r.cash_year}</span></td>
        <td className="min-w-44 whitespace-normal text-left"><strong className={r.warnings.length?"text-warn":""}>{category(r)}</strong>
          {r.reason && <p>{r.reason}</p>}{r.warnings.map(w=><p key={w}>{w}</p>)}</td>
      </tr>)}</tbody></table></div>}
    <p className="text-xs text-muted">Peer median uses at least three other names in the same industry, quarter and financial or nonfinancial group.
      Margin change is in percentage points. Cash conversion uses the latest matched annual period. Financial firms omit margin change, leverage and cash conversion.
      Missing data appears as a dash. This screen does not evaluate ownership or estimate future returns.</p>
  </section>;
}
