// What the company said it will do, and its dates ahead (company-intel-v1): the last
// year's announcements about capacity, orders, deals, capital and outlook, grouped by NSE's
// own subject, and its board meetings and ex-dates to come.
import Link from "next/link";

import { sentimentBadge } from "@/components/news";
import { Badge, Card, EmptyState, shortDate } from "@/components/ui";
import type { StockPlans } from "@/lib/api";

const SHOWN = 4;

export function PlansPanel({ data, error }: { data: StockPlans | null; error?: string }) {
  if (!data) {
    return (
      <Card title="Plans and dates ahead">
        <EmptyState>{error ?? "Couldn't load the company's plans."}</EmptyState>
      </Card>
    );
  }
  const empty = data.groups.length === 0 && data.ahead.length === 0;
  return (
    <Card
      title="Plans and dates ahead"
      subtitle={`What the company told NSE it is doing since ${shortDate(data.since)}, and what is scheduled`}
      action={
        <Link href="/stocks/calendar" className="text-accent hover:underline">
          Calendar
        </Link>
      }
    >
      {empty ? (
        <EmptyState>No plan announcements or dates ahead stored for this stock.</EmptyState>
      ) : (
        <div className="grid gap-5 lg:grid-cols-3">
          <div className="lg:col-span-1">
            <h3 className="mb-1 text-sm font-medium">Dates ahead</h3>
            {data.ahead.length === 0 ? (
              <p className="text-sm text-muted">Nothing scheduled yet.</p>
            ) : (
              <ul className="space-y-1.5 text-sm">
                {data.ahead.map((d) => (
                  <li key={`${d.day}-${d.kind}-${d.what}`} className="flex justify-between gap-3">
                    <span>{d.what}</span>
                    <span className="shrink-0 text-muted">{shortDate(d.day)}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div className="space-y-4 lg:col-span-2">
            {data.groups.length === 0 && <p className="text-sm text-muted">No plan announcements in the last year.</p>}
            {data.groups.map((g) => (
              <div key={g.group}>
                <h3 className="mb-1 text-sm font-medium">
                  {g.name} <span className="font-normal text-muted">({g.items.length})</span>
                </h3>
                <ul className="space-y-2">
                  {g.items.slice(0, SHOWN).map((p, i) => {
                    const badge = sentimentBadge(p.sentiment);
                    return (
                      <li key={`${p.day}-${i}`} className="text-sm">
                        <p className="flex flex-wrap items-center gap-1.5 text-xs text-muted">
                          <span>{shortDate(p.day)}</span>
                          {p.subject && <span>{p.subject}</span>}
                          {badge && <Badge tone={badge.tone}>{badge.text}</Badge>}
                        </p>
                        <p className="line-clamp-3">{p.text}</p>
                        {p.reason && p.sentiment !== null && <p className="text-xs text-muted">{p.reason}</p>}
                      </li>
                    );
                  })}
                </ul>
                {g.items.length > SHOWN && (
                  <p className="mt-1 text-xs text-muted">and {g.items.length - SHOWN} earlier, in the News card below</p>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </Card>
  );
}
