// Calendar: the market's dates ahead (company-intel-v1). Board meetings (results,
// dividends, fund raising, buybacks, bonus, splits) and ex-dates, from NSE's daily
// files, with the stocks I hold and watch marked.
import { FilterLinks, IntelTabs, StockName } from "@/components/intel";
import { Badge, Card, EmptyState, Notice, Page, PageHeader, type Tone, cli, shortDate } from "@/components/ui";
import { type DateAhead, type MarketCalendar, getJson } from "@/lib/api";
import { SCOPES, byDay, daysOf, filterHref, scopeOf } from "@/lib/intel";

export const dynamic = "force-dynamic";

const DAYS = [7, 30, 90] as const;
const DEFAULTS = { days: 30, scope: "nifty500", tag: "" };
const TAG_TONES: Record<string, Tone> = {
  results: "accent",
  dividend: "good",
  bonus: "good",
  split: "neutral",
  buyback: "good",
  fund_raising: "warn",
  rights: "warn",
  other: "neutral",
};

function Row({ d, names }: { d: DateAhead; names: Record<string, string> }) {
  return (
    <li className="flex items-start justify-between gap-3 border-t border-line py-2 first:border-t-0">
      <div className="min-w-0">
        <StockName symbol={d.symbol} name={d.name} />
      </div>
      <div className="flex min-w-0 flex-col items-end gap-1 text-right">
        <span className="text-sm">{d.what}</span>
        <span className="flex flex-wrap justify-end gap-1">
          {d.mine && <Badge tone="accent">{d.mine === "held" ? "you hold" : "watching"}</Badge>}
          {d.tags
            .filter((t) => t !== "other")
            .map((t) => (
              <Badge key={t} tone={TAG_TONES[t] ?? "neutral"}>
                {names[t] ?? t}
              </Badge>
            ))}
        </span>
      </div>
    </li>
  );
}

export default async function CalendarPage({
  searchParams,
}: {
  searchParams: Promise<{ days?: string; scope?: string; tag?: string }>;
}) {
  const sp = await searchParams;
  const days = daysOf(sp.days, DAYS, 30);
  const scope = scopeOf(sp.scope);
  const res = await getJson<MarketCalendar>(`/calendar?days=${days}&scope=${scope}`);
  const c = res.ok ? res.data : null;
  const tag = c && sp.tag && c.tag_names[sp.tag] ? sp.tag : "";
  const shown = c ? c.dates.filter((d) => !tag || d.tags.includes(tag)) : [];
  const mine = shown.filter((d) => d.mine);
  const link = (f: { days?: number; scope?: string; tag?: string }) =>
    filterHref("/stocks/calendar", { days, scope, tag, ...f }, DEFAULTS);

  return (
    <Page>
      <PageHeader
        title="Calendar"
        subtitle="Results, dividends, splits, bonuses, buybacks and fund raising ahead, from NSE's daily files."
        action={<IntelTabs current="/stocks/calendar" />}
      />
      <div className="flex flex-col gap-2">
        <div className="flex flex-wrap gap-x-6 gap-y-2">
          <FilterLinks
            label="Ahead"
            current={String(days)}
            options={DAYS.map((d) => ({ value: String(d), label: `${d} days`, href: link({ days: d }) }))}
          />
          <FilterLinks
            label="Stocks"
            current={scope}
            options={SCOPES.map((s) => ({ value: s.key, label: s.label, href: link({ scope: s.key }) }))}
          />
        </div>
        {c && (
          <FilterLinks
            label="Kind"
            current={tag}
            options={[
              { value: "", label: `All (${c.dates.length})`, href: link({ tag: "" }) },
              ...Object.entries(c.counts)
                .filter(([key]) => key !== "other")
                .sort((a, b) => b[1] - a[1])
                .map(([key, n]) => ({ value: key, label: `${c.tag_names[key] ?? key} (${n})`, href: link({ tag: key }) })),
            ]}
          />
        )}
      </div>
      {!c ? (
        <EmptyState>{res.ok ? "" : res.error}</EmptyState>
      ) : shown.length === 0 ? (
        <EmptyState command={cli("daily")}>
          Nothing scheduled for {c.scope_words} from {shortDate(c.start)} to {shortDate(c.end)}. The daily run stores
          NSE&apos;s board meetings and upcoming corporate actions each evening.
        </EmptyState>
      ) : (
        <>
          {scope !== "mine" && mine.length > 0 && (
            <Card title="Your stocks" subtitle="Held or on the watchlist">
              <ul>
                {mine.map((d) => (
                  <li key={`${d.day}-${d.symbol}-${d.kind}`} className="flex justify-between gap-3 border-t border-line py-1.5 text-sm first:border-t-0">
                    <span>
                      <span className="font-semibold">{d.symbol}</span> · {d.what}
                    </span>
                    <span className="shrink-0 text-muted">{shortDate(d.day)}</span>
                  </li>
                ))}
              </ul>
            </Card>
          )}
          <div className="grid gap-5 md:grid-cols-2">
            {byDay(shown).map(([day, rows]) => (
              <Card key={day} title={shortDate(day)} subtitle={`${rows.length} compan${rows.length === 1 ? "y" : "ies"}`}>
                <ul>
                  {rows.map((d) => (
                    <Row key={`${d.symbol}-${d.kind}-${d.what}`} d={d} names={c.tag_names} />
                  ))}
                </ul>
              </Card>
            ))}
          </div>
        </>
      )}
      <Notice>
        A board meeting date is when the board meets; results usually come out that evening or the next morning.
        Buying on or after the ex-date doesn&apos;t get that dividend, bonus or split. Dates can change: the
        company&apos;s own announcement is the final word.
      </Notice>
    </Page>
  );
}
