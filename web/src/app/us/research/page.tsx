import { Badge, Card, EmptyState, Notice, Page, PageHeader, Table, Td, Th, pctText, shortDate } from "@/components/ui";
import { getUsJson, usCli, type UsOverview } from "@/lib/us";
import { usd } from "@/lib/us-format";

export const dynamic = "force-dynamic";

// The studies run before the US engine existed, with their headline results
// (docs/backtests/us-*). Static: they are reports, not live data.
const STUDIES = [
  {
    name: "sector-trend-us-v1",
    path: "docs/backtests/us-sector-trend-v1/report.md",
    result: "Fell 30% at worst against SPY's 55%, but after Indian tax $10,000 became $36,327 against SPY's $58,685. Fails Gate T.",
  },
  {
    name: "momentum-us-v1, low-vol-us-v1 (engine)",
    path: "docs/backtests/us-stocks-v1/report.md",
    result: "0.2% and 4.2% a year out of sample (2013-2024) against the S&P 500's 13.6%. Both fail Gate T.",
  },
  {
    name: "momentum-us-v2, low-vol-us-v2 (fully invested)",
    path: "docs/backtests/us-portfolios-v2/report.md",
    result: "13.8% and 9.9% a year before tax against SPY's 13.1%; after Indian tax $320,881 and $248,163 against $348,646. Both fail Gate T.",
  },
];

// US evidence: saved backtest runs with the section 6 gates and Gate T, and the studies.
export default async function UsResearch() {
  const res = await getUsJson<UsOverview>("/us/overview");
  return (
    <Page>
      <PageHeader
        title={
          <span className="flex items-center gap-2">
            US research <Badge tone="accent">USD</Badge>
          </span>
        }
        subtitle="Does any rule beat holding an S&P 500 fund, after costs and Indian tax?"
      />
      <Notice tone="warn">
        Gate T: after costs and Indian tax (30% on gains within 24 months, 12.5% after, the 25% US dividend tax
        credited), a strategy must leave more than SPY bought once and held. On free data nothing can be live-eligible.
      </Notice>
      <Card title="Saved backtest runs" subtitle="The same walk-forward and gates as India's, on the US database">
        {!res.ok ? (
          <EmptyState setup={false} command="docker compose --profile us up -d">{res.error}</EmptyState>
        ) : res.data.backtests.length === 0 ? (
          <EmptyState setup={false} command={usCli("backtest")}>No US backtest saved yet (it needs about 3.3 years of history).</EmptyState>
        ) : (
          <Table stack>
            <thead>
              <tr>
                <Th>Strategy</Th>
                <Th num>Trades</Th>
                <Th num>Expectancy</Th>
                <Th num>A year</Th>
                <Th num>S&amp;P 500</Th>
                <Th num>Gates</Th>
                <Th>Gate T</Th>
              </tr>
            </thead>
            <tbody>
              {res.data.backtests.map((b) => (
                <tr key={b.run_id}>
                  <Td label="Strategy">
                    <span className="font-medium">{b.strategy_version}</span>
                    <div className="text-xs text-muted">
                      run {b.run_id}
                      {b.created_at ? `, ${shortDate(b.created_at)}` : ""}
                    </div>
                  </Td>
                  <Td label="Trades" num>{b.trades ?? "-"}</Td>
                  <Td label="Expectancy" num>{b.expectancy_r === null ? "-" : `${b.expectancy_r.toFixed(2)}R`}</Td>
                  <Td label="A year" num>{b.cagr === null ? "-" : pctText(b.cagr * 100, 1)}</Td>
                  <Td label="S&P 500" num>{b.benchmark_cagr === null ? "-" : pctText(b.benchmark_cagr * 100, 1)}</Td>
                  <Td label="Gates" num>
                    {b.gates_passed} of {b.gates_total}
                  </Td>
                  <Td label="Gate T">
                    {b.gate_t?.passed === true ? (
                      <Badge tone="good">passes</Badge>
                    ) : b.gate_t?.passed === false ? (
                      <Badge tone="bad">fails</Badge>
                    ) : (
                      <Badge>not judged</Badge>
                    )}
                    {b.gate_t && (
                      <div className="text-xs text-muted">
                        {usd(b.gate_t.strategy_after_tax, 0)} after tax
                        {b.gate_t.spy_after_tax !== undefined ? ` vs SPY ${usd(b.gate_t.spy_after_tax, 0)}` : ""}
                      </div>
                    )}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
      <Card title="Studies" subtitle="Run once on rules committed before the run; reports in the repository">
        <ul className="space-y-3 text-sm">
          {STUDIES.map((s) => (
            <li key={s.name}>
              <p className="font-medium">{s.name}</p>
              <p className="text-muted">{s.result}</p>
              <p className="text-xs text-muted">{s.path}</p>
            </li>
          ))}
        </ul>
      </Card>
    </Page>
  );
}
