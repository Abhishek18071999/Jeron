// Big money: who bought and sold in size across the market (company-intel-v1). Bulk and
// block deals by firms that kept the shares, insider buying on the market (clusters
// first) and promoter selling. Information, not a signal (docs/decisions/0011).
import { FilterLinks, IntelTabs, StockName } from "@/components/intel";
import { Badge, Card, EmptyState, Help, Notice, Page, PageHeader, Table, Td, Th, cli, shortDate, signTone } from "@/components/ui";
import { type InsiderStock, type MarketMoney, type StockMoney, getJson } from "@/lib/api";
import { SCOPES, crore, daysOf, filterHref, scopeOf } from "@/lib/intel";

export const dynamic = "force-dynamic";

const DAYS = [7, 30, 90, 365] as const;
const DEFAULTS = { days: 30, scope: "nifty500" };

function MoneyTable({ rows, side }: { rows: StockMoney[]; side: "buy" | "sell" }) {
  if (rows.length === 0) return <p className="text-sm text-muted">None in this period.</p>;
  return (
    <Table stack>
      <thead>
        <tr>
          <Th>Stock</Th>
          <Th num>Net</Th>
          <Th>{side === "buy" ? "Biggest buyer" : "Biggest seller"}</Th>
          <Th num>Last</Th>
        </tr>
      </thead>
      <tbody>
        {rows.map((s) => (
          <tr key={s.symbol}>
            <Td label="Stock">
              <StockName symbol={s.symbol} name={s.name} />
            </Td>
            <Td label="Net" num>
              <div>
                <span className={signTone(Number(s.net_value))}>{crore(s.net_value, true)}</span>
                <span className="block text-xs font-normal text-muted">
                  {s.deals} deal{s.deals === 1 ? "" : "s"}
                  {s.block_deals ? `, ${s.block_deals} block` : ""}
                </span>
              </div>
            </Td>
            <Td label={side === "buy" ? "Biggest buyer" : "Biggest seller"}>
              <div>
                {side === "buy" ? s.top_buyer : s.top_seller}
                <span className="block text-xs text-muted">
                  {side === "buy" ? "bought" : "sold"} {crore(side === "buy" ? s.top_buyer_value : s.top_seller_value)} net
                </span>
              </div>
            </Td>
            <Td label="Last" num>{shortDate(s.last_day)}</Td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

function InsiderTable({ rows, mode }: { rows: InsiderStock[]; mode: "buying" | "selling" }) {
  if (rows.length === 0) return <p className="text-sm text-muted">None in this period.</p>;
  return (
    <Table stack>
      <thead>
        <tr>
          <Th>Stock</Th>
          <Th num>{mode === "buying" ? "Net bought" : "Promoters sold"}</Th>
          <Th>Who</Th>
          <Th num>Last</Th>
        </tr>
      </thead>
      <tbody>
        {rows.map((s) => (
          <tr key={s.symbol}>
            <Td label="Stock">
              <StockName symbol={s.symbol} name={s.name} />
            </Td>
            <Td label={mode === "buying" ? "Net bought" : "Promoters sold"} num className={mode === "buying" ? "text-good" : "text-bad"}>
              {mode === "buying" ? crore(s.net_value, true) : crore(s.promoter_sold)}
            </Td>
            <Td label="Who">
              <div>
                <span className="flex flex-wrap items-center justify-end gap-1.5 sm:justify-start">
                  {mode === "buying" && s.cluster && <Badge tone="good">cluster</Badge>}
                  <span>
                    {mode === "buying"
                      ? `${s.buyers} buying${s.sellers ? `, ${s.sellers} selling` : ""}`
                      : `${s.sellers} selling${s.buyers ? `, ${s.buyers} buying` : ""}`}
                  </span>
                </span>
                {s.promoter_bought !== "0" && mode === "buying" && (
                  <span className="block text-xs text-muted">promoters {crore(s.promoter_bought)}</span>
                )}
                {s.other_modes > 0 && (
                  <span className="block text-xs text-muted">
                    +{s.other_modes} ESOP, gift or off-market (not summed)
                  </span>
                )}
              </div>
            </Td>
            <Td label="Last" num>{shortDate(s.last_disclosed)}</Td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

export default async function BigMoney({ searchParams }: { searchParams: Promise<{ days?: string; scope?: string }> }) {
  const sp = await searchParams;
  const days = daysOf(sp.days, DAYS, 30);
  const scope = scopeOf(sp.scope);
  const res = await getJson<MarketMoney>(`/deals/market?days=${days}&scope=${scope}`);
  const m = res.ok ? res.data : null;
  const nothing = m && !m.deals_coverage.days && !m.insider_coverage.days;

  return (
    <Page>
      <PageHeader
        title="Big money"
        subtitle="Who bought and sold in size: bulk and block deals, and insiders trading their own company's shares."
        action={<IntelTabs current="/stocks/money" />}
      />
      <div className="flex flex-wrap gap-x-6 gap-y-2">
        <FilterLinks
          label="Period"
          current={String(days)}
          options={DAYS.map((d) => ({
            value: String(d),
            label: d === 365 ? "1 year" : `${d} days`,
            href: filterHref("/stocks/money", { days: d, scope }, DEFAULTS),
          }))}
        />
        <FilterLinks
          label="Stocks"
          current={scope}
          options={SCOPES.map((s) => ({ value: s.key, label: s.label, href: filterHref("/stocks/money", { days, scope: s.key }, DEFAULTS) }))}
        />
      </div>
      {!m ? (
        <EmptyState>{res.ok ? "" : res.error}</EmptyState>
      ) : nothing ? (
        <EmptyState command={cli("deals")}>
          No deals or insider trades stored for this period. The daily run collects each
          evening&apos;s bulk and block deals; insider trades come from the CSV saved from
          nseindia.com (or a file dropped in imports/).
        </EmptyState>
      ) : (
        <>
          <div className="grid gap-5 lg:grid-cols-2">
            <Card
              title={
                <>
                  Net buying in bulk and block deals
                  <Help text="Per stock, what the firms that kept their shares bought minus what they sold. Firms that bought and sold the same stock the same day (market makers, high-frequency traders) are left out: they move volume, they don't take a view." />
                </>
              }
              subtitle={`${m.scope_words}, ${shortDate(m.since)} to ${shortDate(m.day)}`}
            >
              <MoneyTable rows={m.buying} side="buy" />
            </Card>
            <Card title="Net selling in bulk and block deals" subtitle="A large holder selling: a fund exiting, a promoter cutting its stake">
              <MoneyTable rows={m.selling} side="sell" />
            </Card>
            <Card
              title={
                <>
                  Insider buying on the market
                  <Help text="Promoters, directors and employees buying their own company's shares on the exchange, at a price they chose (SEBI's insider-trading disclosures). A cluster is two or more different insiders buying in the period, the pattern studies find most informative. ESOPs, gifts and off-market transfers are counted, not summed." />
                </>
              }
              subtitle="Clusters first, then by value"
            >
              <InsiderTable rows={m.insider_buying} mode="buying" />
            </Card>
            <Card title="Promoter selling on the market" subtitle="Promoters and the promoter group selling on the exchange">
              <InsiderTable rows={m.promoter_selling} mode="selling" />
            </Card>
          </div>
          <Card title="The biggest single deals" subtitle="By firms that kept the shares">
            {m.biggest.length === 0 ? (
              <p className="text-sm text-muted">None in this period.</p>
            ) : (
              <Table stack>
                <thead>
                  <tr>
                    <Th>Day</Th>
                    <Th>Stock</Th>
                    <Th>Who</Th>
                    <Th num>Value</Th>
                    <Th num>Price</Th>
                  </tr>
                </thead>
                <tbody>
                  {m.biggest.map((d, i) => (
                    <tr key={`${d.day}-${d.symbol}-${d.client}-${i}`}>
                      <Td label="Day">{shortDate(d.day)}</Td>
                      <Td label="Stock">
                        <StockName symbol={d.symbol} name={d.name} />
                      </Td>
                      <Td label="Who">
                        <span className="flex flex-wrap items-center justify-end gap-1.5 sm:justify-start">
                          <Badge tone={d.side === "buy" ? "good" : "bad"}>{d.side === "buy" ? "bought" : "sold"}</Badge>
                          <Badge>{d.kind}</Badge>
                          <span>{d.client}</span>
                        </span>
                      </Td>
                      <Td label="Value" num>{crore(d.value)}</Td>
                      <Td label="Price" num>₹{Number(d.price).toLocaleString("en-IN")}</Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            )}
          </Card>
          <p className="text-xs text-muted">
            Stored: deals on {m.deals_coverage.days} day{m.deals_coverage.days === 1 ? "" : "s"}
            {m.deals_coverage.first ? ` (${shortDate(m.deals_coverage.first)} to ${shortDate(m.deals_coverage.last)})` : ""};
            insider disclosures on {m.insider_coverage.days} day{m.insider_coverage.days === 1 ? "" : "s"}.{" "}
            {m.day_trader_deals > 0 && `${m.day_trader_deals} same-day trading deals left out. `}
            NSE&apos;s archive keeps only the latest day&apos;s deals, so a day Jeron missed stays missing unless imported.
          </p>
        </>
      )}
      <Notice>
        Facts about trades already made, published after them: information, not a buy or sell signal. Nothing here
        changes a score or a strategy until a pre-registered backtest says it helps.
      </Notice>
    </Page>
  );
}
