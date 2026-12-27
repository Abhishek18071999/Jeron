import Link from "next/link";
import { Card, Stat, pctText, inr, inrSigned, Table, Td, Th } from "@/components/ui";
import { getJson, type StockView, type BacktestTrade, type JournalEntry, type EquityPoint } from "@/lib/api";
import { afterExit, discipline, exits, windows } from "@/lib/trade-review";

export function Discipline({ entries }: { entries: JournalEntry[] }) {
  if (!entries.length) return null;
  const d = discipline(entries);
  return <Card title="Plan and execution review" subtitle="Closed journal positions grouped by your own assessment. Differences can reflect trade selection.">
    <div className="grid gap-3 sm:grid-cols-3">{d.groups.map(g =>
      <Stat key={g.label} label={g.label + " · " + g.count} value={g.count ? inrSigned(g.pnl) : "—"}
        sub={g.mean == null ? "No recorded R" : g.mean.toFixed(2) + "R average across " + g.n} />)}</div>
    <p className="mt-3 text-sm">Charges {inr(d.charges)} · {d.estimated} fills with estimated charges</p>
    <p className="mt-2 text-sm">{d.matched} of {d.total} buy fills comparable to a signal.
      {d.matched > 0 && <> {d.above} above the entry ceiling by {inr(d.excess)} in total. {d.late} after expiry.</>}</p>
    {d.exceptions.length > 0 && <details className="my-3 text-sm">
      <summary className="cursor-pointer">Review {d.exceptions.length} journal entries</summary>
      {d.exceptions.map(r => <Link key={r.id} href={"/journal/" + r.id}
        className="block border-b border-line py-2 hover:underline">{r.day} · {r.ticker} · {r.notes.join(" · ")}</Link>)}
    </details>}
    <p className="mt-1 text-xs text-muted">Excludes restated prices from entry comparisons. The ceiling difference measures extra entry cost relative to the signal, without assuming a fill was available there.</p>
  </Card>;
}

export async function ExitReview({ entry }: { entry: JournalEntry }) {
  const date = entry.position.last_date;
  if (entry.position.status !== "closed" || !date) return null;
  const data = await getJson<StockView>("/stocks/" + encodeURIComponent(entry.ticker) + "?sessions=1000");
  const rows = data.ok ? afterExit(data.data.candles,date) : [];
  return <Card title="After the exit" subtitle={"Adjusted closes since " + date + " · price changes from the final exit day's close. Excludes dividends, fills and fees."}>
    {rows.length ? <Table><thead><tr><Th>Bars</Th><Th>Through</Th><Th num>End</Th><Th num>Highest</Th><Th num>Lowest</Th></tr></thead>
      <tbody>{rows.map(r => <tr key={r.n}><Td>{r.n}</Td><Td>{r.end}</Td>
        {[r.change,r.high,r.low].map((v,i) => <Td num key={i}>{pctText(v,2,true)}</Td>)}</tr>)}</tbody>
    </Table> : <p>Need the exit close and at least five later observations in the latest 1,000 sessions.</p>}
  </Card>;
}

export function Robustness({ trades, points, split }: { trades: BacktestTrade[]; points: EquityPoint[]; split: string }) {
  const grouped = exits(trades);
  const test = points.filter(p => p.date < split);
  const hold = test.slice(-1).concat(points.filter(p => p.date >= split));
  return <Card title="Return stability and exit costs" subtitle="Overlapping 252-session windows against the stored benchmark. These observations are correlated.">
    {[test,hold].map((series,i) => {
      const r = windows(series);
      return <p className="text-sm" key={i}>{i ? "Holdout" : "Test"} · {r ?
        r.wins + " of " + r.count + " ahead, excess return from " + r.worst.toFixed(2) + " to " + r.best.toFixed(2) + " pp"
        : "Insufficient matched history"}</p>;
    })}
    {grouped.length > 0 && <><p className="my-3 text-xs text-muted">Closed trades only. Stress subtracts an extra 0.10% on each entry and exit using recorded prices and shares. Position sizes stay fixed.</p>
      <Table><thead><tr><Th>Exit</Th><Th num>Trades</Th><Th num>Avg R</Th><Th num>Net</Th><Th num>Stressed</Th></tr></thead>
        <tbody>{grouped.map(g => <tr key={g.label}><Td>{g.label}</Td><Td num>{g.count}</Td>
          <Td num>{g.mean.toFixed(2)}</Td><Td num>{inrSigned(g.net)}</Td><Td num>{inrSigned(g.stressed)}</Td></tr>)}</tbody>
      </Table></>}
  </Card>;
}
