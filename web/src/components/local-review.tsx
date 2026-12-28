"use client";

import { useState } from "react";
import { benchmark, excerpts, priceCheck, reconcile } from "@/lib/local-review";

type Inputs = {mode:"positions";positions:{ticker:string;shares:number}[]}
  | {mode:"benchmark";points:{date:string;equity:number}[];split:string}
  | {mode:"prices";ticker:string;candles:{time:string;close:string}[]}
  | {mode:"documents"};

function parse(data:string,source:Inputs) {
  try {
    if(source.mode==="prices")return {mode:"prices",report:priceCheck(data,source.candles)} as const;
    if(source.mode==="positions")return {mode:"positions",rows:reconcile(data,source.positions)} as const;
    if(source.mode==="benchmark")return {mode:"benchmark",rows:benchmark(data,source.points,source.split)} as const;
    return {mode:"documents",rows:excerpts(data)} as const;
  } catch(e) {
    return {mode:"error",message:e instanceof Error?e.message:"Cannot read input."} as const;
  }
}

function Results({data,source,pdf}:{data:string;source:Inputs;pdf:boolean}) {
  const parsed=parse(data,source);
  if(parsed.mode==="error")return <p role="alert" className="text-warn">{parsed.message}</p>;
  if(parsed.mode==="prices") {
    const r=parsed.report;
    return <div className="max-h-80 overflow-auto">
      <p>{r.compared} common dates, {r.onlyFile} file-only, {r.onlyChart} chart-only.
        Differences above 0.5% of the file price: {r.gaps.length}.</p>
      {r.gaps.map(g=><p key={g.day} className="tabular-nums">{g.day} / Jeron {g.local.toFixed(2)} / File {g.external.toFixed(2)} / {g.pct.toFixed(2)}%</p>)}
    </div>;
  }
  if(parsed.mode==="positions") {
      const differences=parsed.rows;
      return differences.length ? <div className="max-h-80 overflow-auto"><table className="w-full text-right tabular-nums">
        <thead><tr><th className="text-left">Ticker</th><th>Broker</th><th>Journal</th><th>Broker − journal</th></tr></thead>
        <tbody>{differences.map(r=><tr className="border-t border-line" key={r.symbol}>
          <td className="py-1 text-left">{r.symbol}</td><td>{r.actual}</td><td>{r.recorded}</td><td>{r.difference}</td>
        </tr>)}</tbody></table></div> : <p>All quantities match the journal.</p>;
    }
    if(parsed.mode==="benchmark") return <div>{parsed.rows.map(r=>
      <p key={r.phase} className="mb-2"><strong>{r.phase} · {r.from} to {r.to}</strong><br />
        Cumulative return · Strategy {r.strategy.toFixed(2)}% · Index {r.index.toFixed(2)}% · Difference {r.spread.toFixed(2)} pp</p>)}</div>;
    return <div>{parsed.rows.map(r=><details key={r.topic} className="border-t border-line py-2">
      <summary className="cursor-pointer">{r.topic} · {r.count} matching {pdf?"pages":"lines"}</summary>
      {r.items.map(i=><p key={i.line} className="mt-2 break-words"><strong>{pdf?"Page":"Line"} {i.line}</strong> {i.text}</p>)}
    </details>)}</div>;
}

export function LocalReview(source:Inputs) {
  const [data,setData]=useState("");
  const [error,setError]=useState("");
  const [pdf,setPdf]=useState(false);
  const [progress,showProgress]=useState("");
  const doc=source.mode==="documents";
  return <details className="my-4 rounded-xl border border-line bg-surface p-4 text-sm" open={doc}>
    <summary className="cursor-pointer font-medium">{doc?"Annual report and call transcript review":
      source.mode==="prices"?"Check "+source.ticker+" against independent prices":source.mode==="positions"?"Reconcile broker holdings":"Compare a total-return index"}</summary>
    <p className="my-2 text-xs text-muted">{doc?
      "Use a searchable PDF (up to 600 pages) or UTF-8 text. Image-only documents require OCR first. Keyword matches show the first 15 excerpts per topic. Check the surrounding context, including negations.":
      source.mode==="prices"?"Choose a date,close CSV for this ticker. Use ISO dates and matching split/bonus-adjusted INR closes without dividend adjustments. Confirm symbol and adjustment basis before interpreting differences.":
      source.mode==="positions"?"Use a complete holdings CSV with columns symbol,quantity for the same date as the portfolio. Combine lots per NSE symbol. Missing rows count as zero. No trades are imported.":
      "Use an official total-return series for the same market. CSV columns date,close with YYYY-MM-DD dates and decimal levels. Verify the index identity. All strategy dates are required."}
      {" "}Files stay in this browser tab and are discarded on reload. Maximum {doc?30:5} MB.</p>
    <input className="mb-3 w-full" type="file" aria-label={doc?"Report or transcript":source.mode==="prices"?"Independent prices CSV":source.mode==="positions"?"Holdings CSV":"Benchmark CSV"}
      disabled={!!progress} accept={doc?".pdf,.txt,.md":".csv"} onChange={async e=>{
        const input=e.currentTarget,file=input.files?.[0];
        setData("");setError("");
        if(!file)return;
        try{
          if(!file.size || file.size>(doc?30000000:5000000))throw Error();
          showProgress("Reading file…");
          const bytes=await file.arrayBuffer();
          const isPdf=doc && file.name.toLowerCase().endsWith(".pdf");
          setPdf(isPdf);
          const value=isPdf ? await (await import("@/lib/document-text")).documentText(bytes,
            (page,total)=>showProgress("Reading page "+page+" of "+total)) :
            new TextDecoder("utf-8",{fatal:true}).decode(bytes);
          if(!value.trim() || value.includes("\u0000") || value.startsWith("%PDF"))throw Error();
          if(input.files?.[0]===file)setData(value);
        }catch{if(input.files?.[0]===file)setError(doc?"Check document size and format. Use searchable, unencrypted PDF or UTF-8 text.":"Choose a nonempty UTF-8 CSV up to 5 MB.");}
        finally {showProgress("");}
      }} />
    {progress && <p role="status">{progress}</p>}
    {error && <p role="alert">{error}</p>}
    {data && <Results pdf={pdf} source={source} data={data} />}
  </details>;
}
