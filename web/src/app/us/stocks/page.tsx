import { Badge, Card, EmptyState, Page, PageHeader, Table, Td, Th, shortDate } from "@/components/ui";
import { getUsJson, usCli, type UsScan } from "@/lib/us";
import { usd } from "@/lib/us-format";

export const dynamic = "force-dynamic";

const EXCLUSION_LABELS: Record<string, string> = {
  no_bar: "No price for the day",
  low_price: "Below $5",
  low_turnover: "Median dollar volume below $20M",
  short_history: "Under 200 sessions of history",
};

// The US scan, every S&P 500 member that passed the universe rules, ranked.
export default async function UsStocks() {
  const res = await getUsJson<UsScan>("/us/scan");
  return (
    <Page>
      <PageHeader
        title={
          <span className="flex items-center gap-2">
            US stocks <Badge tone="accent">S&amp;P 500</Badge>
          </span>
        }
        subtitle={res.ok && res.data.date ? `Scan of ${shortDate(res.data.date)} (New York close), score tech-us-v1` : "The US daily scan"}
      />
      {!res.ok ? (
        <EmptyState setup={false} command="docker compose --profile us up -d">{res.error}</EmptyState>
      ) : !res.data.date ? (
        <EmptyState setup={false} command={usCli("scan")}>No US scan yet.</EmptyState>
      ) : (
        <>
          {Object.keys(res.data.exclusions ?? {}).length > 0 && (
            <Card title="Left out today">
              <ul className="space-y-1 text-sm">
                {Object.entries(res.data.exclusions).map(([key, v]) => (
                  <li key={key}>
                    <span className="font-medium">{EXCLUSION_LABELS[key] ?? key}</span>: {v.count}
                    {v.symbols.length > 0 && <span className="text-muted"> ({v.symbols.slice(0, 12).join(", ")})</span>}
                  </li>
                ))}
              </ul>
            </Card>
          )}
          <Card title={`${res.data.universe_size} stocks, ranked`}>
            <Table stack>
              <thead>
                <tr>
                  <Th>#</Th>
                  <Th>Stock</Th>
                  <Th>Sector</Th>
                  <Th num>Score</Th>
                  <Th num>Close</Th>
                </tr>
              </thead>
              <tbody>
                {res.data.rows.map((r) => (
                  <tr key={r.symbol}>
                    <Td label="#">{r.rank}</Td>
                    <Td label="Stock" className="font-medium">{r.symbol}</Td>
                    <Td label="Sector" className="text-muted">{r.sector ?? "-"}</Td>
                    <Td label="Score" num>{r.score.toFixed(1)}</Td>
                    <Td label="Close" num>{usd(r.close)}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </Card>
        </>
      )}
    </Page>
  );
}
