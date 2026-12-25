import Link from "next/link";

import { Badge, Card, EmptyState, Notice, Page, PageHeader, Stat, Table, Td, Th, pctText, shortDate } from "@/components/ui";
import { getUsJson, usCli, type UsOverview } from "@/lib/us";
import { qualityTone, usd, usSession } from "@/lib/us-format";
import { NYSE_HOLIDAYS } from "@/lib/us-holidays";

export const dynamic = "force-dynamic";

// The US instance's Today page (decision 0021, docs/plans/US5.md): its own data, scan,
// paper accounts and research signals, in dollars and New York time, with IST beside.
export default async function UsToday() {
  const clock = usSession(new Date(), NYSE_HOLIDAYS);
  const res = await getUsJson<UsOverview>("/us/overview");
  return (
    <Page>
      <PageHeader
        title={
          <span className="flex items-center gap-2">
            USA <Badge tone="accent">NYSE · Nasdaq · USD</Badge>
          </span>
        }
        subtitle={clock.text}
      />
      {!res.ok ? (
        <EmptyState setup={false} command="docker compose --profile us up -d">{res.error}</EmptyState>
      ) : (
        <Overview o={res.data} />
      )}
    </Page>
  );
}

function Overview({ o }: { o: UsOverview }) {
  const data = o.data;
  const scan = o.scan;
  const signals = o.signals.rows;
  return (
    <>
      <Notice tone="warn">
        Free data (it misses delisted companies): every US result and signal is research only. {o.baseline}
      </Notice>
      <Card>
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <Stat
            label="Data"
            value={data ? data.status.toUpperCase() : "none yet"}
            tone={qualityTone(data?.status)}
            sub={data ? `${shortDate(data.date)} · ${data.with_bar}/${data.members} members` : "the first backfill runs by itself"}
          />
          <Stat
            label="Scan"
            value={scan ? (scan.status === "ok" ? `${scan.universe_size} stocks` : "blocked") : "-"}
            sub={scan ? shortDate(scan.date) : "after the first daily run"}
          />
          <Stat label="Research signals" value={signals.length} sub={o.signals.date ? shortDate(o.signals.date) : "none yet"} />
          <Stat label="Paper accounts" value={o.paper.length} sub="research only on free data" />
        </div>
        {data && (data.problems.length > 0 || data.warnings.length > 0) && (
          <ul className="mt-3 list-disc pl-5 text-sm text-muted">
            {[...data.problems, ...data.warnings].map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        )}
        {!data && <div className="mt-3"><EmptyState setup={false} command={usCli("backfill --start 2010-01-01")}>No US prices stored yet.</EmptyState></div>}
        {o.backups && (
          <p className={`mt-3 text-xs ${o.backups.problem ? "text-bad" : "text-muted"}`}>
            Backups (backups-us): {o.backups.problem ?? `${o.backups.count} kept, newest ${o.backups.newest ?? "-"}`}
            {o.backups.restore_ok === false ? "; the last test restore failed" : ""}
          </p>
        )}
      </Card>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Top of the scan" subtitle="tech-us-v1: trend, momentum, volume and strength against the S&P 500" action={<Link className="underline" href="/us/stocks">All</Link>}>
          {scan && scan.rows.length > 0 ? (
            <Table stack>
              <thead>
                <tr>
                  <Th>#</Th>
                  <Th>Stock</Th>
                  <Th num>Score</Th>
                  <Th num>Close</Th>
                </tr>
              </thead>
              <tbody>
                {scan.rows.slice(0, 10).map((r) => (
                  <tr key={r.symbol}>
                    <Td label="#">{r.rank}</Td>
                    <Td label="Stock">
                      <span className="font-medium">{r.symbol}</span> <span className="text-xs text-muted">{r.sector ?? ""}</span>
                    </Td>
                    <Td label="Score" num>{r.score.toFixed(1)}</Td>
                    <Td label="Close" num>{usd(r.close)}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          ) : (
            <EmptyState setup={false} command={usCli("scan")}>{scan?.status === "blocked" ? `Blocked: ${scan.reasons.join("; ")}` : "No US scan yet."}</EmptyState>
          )}
        </Card>

        <Card title="Research signals" subtitle="From the US paper accounts; not for real money on free data">
          {signals.length > 0 ? (
            <Table stack>
              <thead>
                <tr>
                  <Th>Stock</Th>
                  <Th num>Entry zone</Th>
                  <Th num>Stop</Th>
                  <Th num>Valid</Th>
                </tr>
              </thead>
              <tbody>
                {signals.map((s) => (
                  <tr key={`${s.ticker}-${s.strategy_version}`}>
                    <Td label="Stock">
                      <span className="font-medium">{s.ticker}</span> <Badge>research</Badge>
                      <div className="text-xs text-muted">{s.strategy_version}</div>
                    </Td>
                    <Td label="Entry zone" num>
                      {usd(s.entry_low)}–{usd(s.entry_high)}
                    </Td>
                    <Td label="Stop" num>{usd(s.stop)}</Td>
                    <Td label="Valid" num>{shortDate(s.valid_until)}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          ) : (
            <EmptyState setup={false} command={usCli("paper")}>No US research signals yet.</EmptyState>
          )}
        </Card>
      </div>

      <Card title="Paper accounts" subtitle="Replayed each day by the same engine as India's, in dollars" action={<Link className="underline" href="/us/research">Evidence</Link>}>
        {o.paper.length > 0 ? (
          <Table stack>
            <thead>
              <tr>
                <Th>Strategy</Th>
                <Th num>Equity</Th>
                <Th num>Return</Th>
                <Th num>Open</Th>
                <Th num>Since</Th>
              </tr>
            </thead>
            <tbody>
              {o.paper.map((a) => (
                <tr key={a.strategy_version}>
                  <Td label="Strategy">
                    {a.strategy_version} {a.research_only && <Badge>research</Badge>}
                  </Td>
                  <Td label="Equity" num>{usd(a.equity, 0)}</Td>
                  <Td label="Return" num>{pctText(a.return_pct, 1, true)}</Td>
                  <Td label="Open" num>{a.open_positions ?? 0}</Td>
                  <Td label="Since" num>{shortDate(a.start_date)}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        ) : (
          <EmptyState setup={false} command={usCli("backtest")}>Paper accounts open after the first US backtest.</EmptyState>
        )}
      </Card>
    </>
  );
}
