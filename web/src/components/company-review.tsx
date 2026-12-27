import { Valuation } from "./assumptions";
import Link from "next/link";
import { Card, Stat, pctText, inr } from "@/components/ui";
import { screen } from "@/lib/company-review";
import type { StockFundamentals, StockShareholding } from "@/lib/api";

export function CompanyReview({ ticker, f, h }: {
  ticker: string; f: StockFundamentals | null; h: StockShareholding | null;
}) {
  const { label, flags, c, o, sales, eps } = screen(f, h);
  const pp = (x: number) => (x > 0 ? "+" : "") + x.toFixed(2) + " pp";
  return <Card title={<Link href={"/stocks/" + encodeURIComponent(ticker)} className="underline">{ticker} · Growth and ownership</Link>}
    subtitle={"Results to " + (f?.quarters[0]?.period_end ?? "—") + " · Holdings to " + (o.end ?? "—")}>
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <Stat label="Sales growth · 12 m" value={sales == null ? "—" : pctText(100 * sales)} />
      <Stat label="EPS growth · 12 m" value={eps == null ? "—" : pctText(100 * eps)} />
      <Stat label="Cash flow / profit" value={c?.conversion == null ? "—" : pctText(100 * c.conversion)}
        sub={f?.financial ? "Excluded for financial firms" : (c?.years.length ?? 0) + " matched annual periods"} />
      <Stat label="FII + DII · quarterly change" value={o.latest ? pp(o.latest.combined) : "—"}
        sub={o.latest ? "Foreign " + pp(o.latest.foreign) + " · Domestic " + pp(o.latest.domestic) : "Comparable pair unavailable"} />
    </div>
    <p className="mt-3 text-sm font-medium">{label} · Long-term research filter</p>
    <p className="mt-1 text-xs text-muted">Positive annual sales and EPS growth, operating cash at least equal to profit in aggregate,
      and rising combined ownership for at least two consecutive quarters. Requires results and ownership within 200 days of their respective data dates and an annual cash record within 550 days. Ownership changes can reflect dilution.
      This exploratory filter has no validated return estimate.</p>
    {o.latest && <p className="mt-2 text-sm">Consecutive ownership increases in the last four comparisons: {o.streak}</p>}
    {flags.map(flag => <p className="mt-2 text-sm text-warn" key={flag}>{flag}</p>)}
    {c && <details className="mt-3 text-sm">
      <summary className="cursor-pointer">Cash reconciliation · {c.divergence} profitable years with negative operating cash flow</summary>
      <p className="mt-2 text-xs text-muted">A positive gap means profit exceeded cash from operations. Check working capital and collections.</p>
      {c.years.map(y => <p key={y.end} className="mt-1 tabular-nums">{y.end} · Profit {inr(y.profit,0)} · Operating cash {inr(y.cash,0)} · Gap {inr(y.gap,0)}</p>)}
    </details>}
    {f?.facts.pe != null && f.facts.pe > 0 && <Valuation pe={f.facts.pe} />}
  </Card>;
}
