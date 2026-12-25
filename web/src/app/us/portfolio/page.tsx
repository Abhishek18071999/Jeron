import { Badge, Card, EmptyState, Notice, Page, PageHeader, Table, Td, Th, shortDate, signTone } from "@/components/ui";
import { getUsJson, usCli, type UsPortfolio } from "@/lib/us";
import { usd } from "@/lib/us-format";

export const dynamic = "force-dynamic";

// My real US positions from the US journal (US7), with the Indian-resident tax view:
// when each lot turns long-term (24 months) and what waiting would save.
export default async function UsPortfolioPage() {
  const res = await getUsJson<UsPortfolio>("/us/portfolio");
  return (
    <Page>
      <PageHeader
        title={
          <span className="flex items-center gap-2">
            US portfolio <Badge tone="accent">USD</Badge>
          </span>
        }
        subtitle={res.ok ? `Valued at the ${shortDate(res.data.as_of)} New York close` : "Your real US positions"}
      />
      {!res.ok ? (
        <EmptyState setup={false} command="docker compose --profile us up -d">{res.error}</EmptyState>
      ) : res.data.positions.length === 0 ? (
        <EmptyState setup={false} command={usCli("tradebook /imports/ibkr-trades.csv")}>
          No US positions yet. Import your Interactive Brokers trades (a Flex Query report of trades, as CSV).
        </EmptyState>
      ) : (
        <>
          <Card title={`Positions: ${usd(res.data.value, 0)}`}>
            <Table stack>
              <thead>
                <tr>
                  <Th>Stock</Th>
                  <Th num>Shares</Th>
                  <Th num>Average</Th>
                  <Th num>Close</Th>
                  <Th num>P&amp;L</Th>
                  <Th num>Stop</Th>
                  <Th>Plan</Th>
                </tr>
              </thead>
              <tbody>
                {res.data.positions.map((p) => (
                  <tr key={p.entry_id}>
                    <Td label="Stock" className="font-medium">{p.symbol}</Td>
                    <Td label="Shares" num>{p.shares}</Td>
                    <Td label="Average" num>{usd(p.avg_entry)}</Td>
                    <Td label="Close" num>{usd(p.last_close)}</Td>
                    <Td label="P&L" num className={signTone(p.pnl)}>{usd(p.pnl, 0)}</Td>
                    <Td label="Stop" num>{usd(p.stop)}</Td>
                    <Td label="Plan">
                      {p.action === "hold" ? <Badge tone="good">hold</Badge> : <Badge tone="bad">{p.action}</Badge>}
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </Card>
          <Card title="Indian tax, lot by lot" subtitle="Long-term after 24 months: 12.5%; before, your slab (30% assumed)">
            <Table stack>
              <thead>
                <tr>
                  <Th>Lot</Th>
                  <Th num>Gain</Th>
                  <Th num>Long-term on</Th>
                  <Th num>Tax now</Th>
                  <Th num>Tax after</Th>
                </tr>
              </thead>
              <tbody>
                {res.data.lots.map((l) => (
                  <tr key={`${l.symbol}-${l.bought}`}>
                    <Td label="Lot">
                      {l.symbol} · {l.shares} from {shortDate(l.bought)}
                    </Td>
                    <Td label="Gain" num className={signTone(l.gain)}>{usd(l.gain, 0)}</Td>
                    <Td label="Long-term on" num>{l.days_left === 0 ? "already" : `${shortDate(l.long_term_on)} (${l.days_left} days)`}</Td>
                    <Td label="Tax now" num>{usd(l.tax_now, 0)}</Td>
                    <Td label="Tax after" num>{usd(l.tax_after, 0)}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </Card>
        </>
      )}
      {res.ok && res.data.notes.length > 0 && (
        <Card title="Notes for an Indian resident">
          <ul className="list-disc space-y-1 pl-5 text-sm">
            {res.data.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </Card>
      )}
      <Notice>Estimates under today&apos;s rules, not tax advice; check with a tax adviser before acting.</Notice>
    </Page>
  );
}
