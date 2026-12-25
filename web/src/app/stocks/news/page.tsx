// News pulse: company-wise good and bad news across the market (company-intel-v1). The
// news brain's score per company (50 is neutral), each company's strongest good and bad
// announcement with the reason, and how the market took it. Information, not a signal.
import Link from "next/link";

import { FilterLinks, IntelTabs, StockName } from "@/components/intel";
import { EVENT_NAMES, sentimentBadge } from "@/components/news";
import { Badge, Card, EmptyState, Help, Notice, Page, PageHeader, cli, shortDate } from "@/components/ui";
import { type CompanyPulse, type NewsPulse, type PulseItem, getJson } from "@/lib/api";
import { SCOPES, daysOf, filterHref, scopeOf, verdictAgrees, verdictText } from "@/lib/intel";

export const dynamic = "force-dynamic";

const DAYS = [7, 30, 90] as const;
const DEFAULTS = { days: 30, scope: "nifty500", event: "" };

function Item({ item }: { item: PulseItem }) {
  const badge = sentimentBadge(item.sentiment);
  const agrees = verdictAgrees(item.sentiment, item.verdict_pct);
  return (
    <div className="mt-1.5 rounded-md bg-surface-2 px-2.5 py-2 text-sm">
      <p className="flex flex-wrap items-center gap-1.5 text-xs text-muted">
        <span>{shortDate(item.day)}</span>
        <Badge>{EVENT_NAMES[item.event_type] ?? item.event_type}</Badge>
        {badge && <Badge tone={badge.tone}>{badge.text}</Badge>}
      </p>
      <p className="mt-1">{item.reason || item.subject || item.text}</p>
      <p className="mt-0.5 text-xs text-muted">
        Market&apos;s verdict: {verdictText(item.verdict_pct)}
        {agrees === true && " (agrees with the label)"}
        {agrees === false && " (disagrees with the label)"}
      </p>
    </div>
  );
}

function Company({ p, side }: { p: CompanyPulse; side: "good" | "bad" }) {
  const strongest = side === "good" ? p.best : p.worst;
  return (
    <li className="border-t border-line py-3 first:border-t-0 first:pt-0">
      <div className="flex items-start justify-between gap-3">
        <StockName symbol={p.symbol} name={p.name} />
        <div className="shrink-0 text-right">
          <span className={`text-lg font-semibold tabular-nums ${side === "good" ? "text-good" : "text-bad"}`}>
            {p.score.toFixed(0)}
          </span>
          <span className="block text-xs text-muted">
            {p.good} good · {p.bad} bad
          </span>
        </div>
      </div>
      {strongest && <Item item={strongest} />}
    </li>
  );
}

export default async function NewsPulsePage({
  searchParams,
}: {
  searchParams: Promise<{ days?: string; scope?: string; event?: string }>;
}) {
  const sp = await searchParams;
  const days = daysOf(sp.days, DAYS, 30);
  const scope = scopeOf(sp.scope);
  const event = sp.event && EVENT_NAMES[sp.event] ? sp.event : "";
  const query = new URLSearchParams({ days: String(days), scope });
  if (event) query.set("event_type", event);
  const res = await getJson<NewsPulse>(`/news/pulse?${query}`);
  const p = res.ok ? res.data : null;
  const link = (f: { days?: number; scope?: string; event?: string }) =>
    filterHref("/stocks/news", { days, scope, event, ...f }, DEFAULTS);

  return (
    <Page>
      <PageHeader
        title="News pulse"
        subtitle="Which companies have the best and the worst news, from their own announcements to NSE."
        action={<IntelTabs current="/stocks/news" />}
      />
      <div className="flex flex-col gap-2">
        <div className="flex flex-wrap gap-x-6 gap-y-2">
          <FilterLinks
            label="Period"
            current={String(days)}
            options={DAYS.map((d) => ({ value: String(d), label: `${d} days`, href: link({ days: d }) }))}
          />
          <FilterLinks
            label="Stocks"
            current={scope}
            options={SCOPES.map((s) => ({ value: s.key, label: s.label, href: link({ scope: s.key }) }))}
          />
        </div>
        <FilterLinks
          label="Kind"
          current={event}
          options={[
            { value: "", label: "All", href: link({ event: "" }) },
            ...Object.entries(EVENT_NAMES)
              .filter(([key]) => key !== "other")
              .map(([key, label]) => ({ value: key, label, href: link({ event: key }) })),
          ]}
        />
      </div>
      {!p ? (
        <EmptyState>{res.ok ? "" : res.error}</EmptyState>
      ) : p.labelled === 0 ? (
        <EmptyState command={cli("news-label")}>
          {p.note ?? "No labelled announcements in this period."}{" "}
          {!p.labeller_ready && (
            <Link href="/setup" className="underline">
              How to add a news labeller
            </Link>
          )}
        </EmptyState>
      ) : (
        <>
          <div className="grid gap-5 lg:grid-cols-2">
            <Card
              title={
                <>
                  Most positive
                  <Help text="The news score: each announcement the labeller read counts from -2 (very bad) to +2 (very good), weighted by its kind (results and regulators most) and fading over weeks. 50 means no news or only neutral news." />
                </>
              }
              subtitle={`${p.scope_words}, ${shortDate(p.since)} to ${shortDate(p.day)}`}
            >
              {p.positive.length === 0 ? (
                <p className="text-sm text-muted">No company above 50 in this period.</p>
              ) : (
                <ul>{p.positive.map((c) => <Company key={c.symbol} p={c} side="good" />)}</ul>
              )}
            </Card>
            <Card
              title={
                <>
                  Most negative
                  <Help text="The market's verdict is the stock's move against the Nifty 500 from the close before the announcement to the close of the session after it: a fact to check the label against, not a forecast." />
                </>
              }
              subtitle={`${p.companies} companies with labelled news, ${p.labelled} announcements`}
            >
              {p.negative.length === 0 ? (
                <p className="text-sm text-muted">No company below 50 in this period.</p>
              ) : (
                <ul>{p.negative.map((c) => <Company key={c.symbol} p={c} side="bad" />)}</ul>
              )}
            </Card>
          </div>
          {p.note && <p className="text-xs text-muted">{p.note}</p>}
        </>
      )}
      <Notice>
        Labels are a language model&apos;s reading of each company&apos;s own announcement (its accuracy on a hand-labelled
        test set comes from the <code>news-eval</code> command), and the market&apos;s verdict is there to check them.
        Information, not a signal: the news score keeps the news-filtered strategies out of a stock below 40, and
        nothing else.
      </Notice>
    </Page>
  );
}
