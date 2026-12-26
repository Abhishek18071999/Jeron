// Who owns the company, quarter by quarter (shareholding-v1, docs/plans/shareholding-v1.md):
// promoter holding, pledged promoter shares (as a share of the promoters' holding and of
// all shares, always both), foreign and domestic institutions, public and retail. The
// direction over a year is the point; a pledge above 25% of the promoters' holding, or up
// 10 points in a year, is fund-v2's hard reject. Information beside the score, not a signal.
import { Card, EmptyState, Help, Notice, Stat, Table, Td, Th, cli, shortDate, signTone } from "@/components/ui";
import type { ShareholdingQuarter, StockShareholding } from "@/lib/api";

// Phones show the latest four filings (a year of direction); wider screens all eight.
const PHONE_ROWS = 4;
const pct = (v: number | null, digits = 2) => (v === null ? "-" : `${v.toFixed(digits)}%`);
const points = (v: number | null) => (v === null ? "-" : `${v > 0 ? "+" : ""}${v.toFixed(2)} pts`);

// "Sep 2026" for a quarterly filing; the date itself for one filed after a capital change.
function quarterName(q: ShareholdingQuarter) {
  if (!q.regular) return `${shortDate(q.quarter_end)} (capital change)`;
  const d = new Date(`${q.quarter_end}T00:00:00`);
  return d.toLocaleDateString("en-IN", { month: "short", year: "numeric" });
}

// The pledge figure the filing gives: pledge only in newer filings, "pledged or
// encumbered" in older ones.
function pledge(q: ShareholdingQuarter): { ofPromoter: number | null; ofTotal: number | null; note: string } {
  if (q.pledged_of_promoter !== null) return { ofPromoter: q.pledged_of_promoter, ofTotal: q.pledged_of_total, note: "pledged" };
  return { ofPromoter: q.encumbered_of_promoter, ofTotal: q.encumbered_of_total, note: "pledged or encumbered" };
}

export function ShareholdingPanel({ data, error }: { data: StockShareholding | null; error?: string }) {
  const title = (
    <>
      Shareholding
      <Help text="From the company's quarterly shareholding filing to NSE. Pledged promoter shares are shown two ways: as a share of the promoters' own holding (the usual measure, and the one fund-v2 rejects above 25%) and as a share of all the company's shares. Older filings only give 'pledged or otherwise encumbered'. A filing counts from the day NSE published it, not from the quarter's end." />
    </>
  );
  if (!data) {
    return (
      <Card title={title}>
        <EmptyState>{error ?? "Couldn't load the shareholding."}</EmptyState>
      </Card>
    );
  }
  if (data.quarters.length === 0) {
    return (
      <Card title={title}>
        {data.loaded ? (
          <EmptyState command={cli(`shareholding-fetch --symbol ${data.symbol}`)}>
            No shareholding filing stored for {data.symbol}: it is outside the stocks Jeron keeps (liquid stocks,
            Nifty 500 and yours).
          </EmptyState>
        ) : (
          <EmptyState command={cli("shareholding-fetch --backfill")}>
            Shareholding isn&apos;t loaded yet. The autopilot loads every company&apos;s history from NSE in the
            background, after the backtests.
          </EmptyState>
        )}
      </Card>
    );
  }
  const latest = data.quarters[0];
  const p = pledge(latest);
  return (
    <Card
      title={title}
      subtitle={`${latest.regular ? `${quarterName(latest)} quarter` : `As on ${quarterName(latest)}`}, filed ${shortDate(latest.filed)}${latest.revised ? " (revised)" : ""}`}
    >
      {data.reject && (
        <div className="mb-3">
          <Notice tone="bad">fund-v2 rejects this stock: {data.reject}</Notice>
        </div>
      )}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat label="Promoters" value={pct(latest.promoter_pct)} sub={`${points(data.promoter_change)} in a year`} />
        <Stat
          label={p.note === "pledged" ? "Pledged" : "Pledged or encumbered"}
          value={pct(p.ofPromoter, 1)}
          sub={`of the promoters' shares; ${pct(p.ofTotal, 1)} of all shares`}
          tone={p.ofPromoter !== null && p.ofPromoter > 25 ? "bad" : "neutral"}
        />
        <Stat
          label="Institutions"
          value={pct(latest.fii_pct !== null && latest.dii_pct !== null ? latest.fii_pct + latest.dii_pct : null)}
          sub={`FII ${pct(latest.fii_pct, 1)}, DII ${pct(latest.dii_pct, 1)}; ${points(data.institution_change)} in a year`}
        />
        <Stat label="Public" value={pct(latest.public_pct)} sub={`retail ${pct(latest.retail_pct, 1)}`} />
      </div>
      {data.flags.length > 0 && (
        <ul className="mt-3 list-disc space-y-0.5 pl-5 text-sm text-warn">
          {data.flags.map((f) => (
            <li key={f}>{f}</li>
          ))}
        </ul>
      )}
      <div className="mt-4">
        <Table stack>
          <thead>
            <tr>
              <Th>Quarter</Th>
              <Th num>Promoters</Th>
              <Th num help="Pledged promoter shares as a share of the promoters' holding; of all shares below.">Pledged</Th>
              <Th num>FII</Th>
              <Th num help="Domestic institutions; mutual funds below.">DII</Th>
              <Th num>Public</Th>
              <Th num>Filed</Th>
            </tr>
          </thead>
          <tbody>
            {data.quarters.map((q, i) => {
              const qp = pledge(q);
              const before = data.quarters[i + 1];
              const change = before && q.promoter_pct !== null && before.promoter_pct !== null ? q.promoter_pct - before.promoter_pct : null;
              return (
                <tr key={`${q.quarter_end}-${q.filed}`} className={i >= PHONE_ROWS ? "stack-hide" : undefined}>
                  <Td label="Quarter">{quarterName(q)}</Td>
                  <Td label="Promoters" num>
                    <div>
                      {pct(q.promoter_pct)}
                      {change !== null && Math.abs(change) >= 0.01 && (
                        <span className={`block text-xs ${signTone(change)}`}>{points(change)}</span>
                      )}
                    </div>
                  </Td>
                  <Td label="Pledged" num>
                    <div>
                      {pct(qp.ofPromoter, 1)}
                      <span className="block text-xs text-muted">{pct(qp.ofTotal, 1)} of all</span>
                    </div>
                  </Td>
                  <Td label="FII" num>{pct(q.fii_pct, 1)}</Td>
                  <Td label="DII" num>
                    <div>
                      {pct(q.dii_pct, 1)}
                      <span className="block text-xs text-muted">MF {pct(q.mf_pct, 1)}</span>
                    </div>
                  </Td>
                  <Td label="Public" num>{pct(q.public_pct, 1)}</Td>
                  <Td label="Filed" num>{shortDate(q.filed)}</Td>
                </tr>
              );
            })}
          </tbody>
        </Table>
      </div>
      <p className="mt-2 text-xs text-muted">
        Information, not a signal. Before mid-2018 only the promoter and public percentages were filed electronically.
        <span className="sm:hidden"> Older quarters show on a wider screen.</span>
      </p>
    </Card>
  );
}
