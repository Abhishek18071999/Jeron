// The company-intelligence pages' shared parts (docs/plans/company-intel-v1.md): the tabs
// between Big money, News pulse and Calendar, and the filter links.
import Link from "next/link";

const PAGES = [
  { href: "/stocks/money", label: "Big money" },
  { href: "/stocks/news", label: "News pulse" },
  { href: "/stocks/calendar", label: "Calendar" },
] as const;

export function IntelTabs({ current }: { current: (typeof PAGES)[number]["href"] }) {
  return (
    <nav aria-label="Company intelligence" className="flex flex-wrap gap-1 rounded-lg bg-surface-2 p-1 text-sm">
      {PAGES.map((p) => (
        <Link
          key={p.href}
          href={p.href}
          aria-current={p.href === current ? "page" : undefined}
          className={`rounded-md px-3 py-1.5 font-medium ${
            p.href === current ? "bg-surface text-fg shadow-sm" : "text-muted hover:text-fg"
          }`}
        >
          {p.label}
        </Link>
      ))}
    </nav>
  );
}

export type FilterOption = { value: string; label: string; href: string };

export function FilterLinks({ label, options, current }: { label: string; options: FilterOption[]; current: string }) {
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-sm">
      <span className="mr-1 text-xs text-muted">{label}</span>
      {options.map((o) => (
        <Link
          key={o.value}
          href={o.href}
          aria-current={o.value === current ? "true" : undefined}
          className={`rounded-full border px-2.5 py-0.5 ${
            o.value === current ? "border-accent bg-accent-bg text-accent" : "border-line text-muted hover:text-fg"
          }`}
        >
          {o.label}
        </Link>
      ))}
    </div>
  );
}

// A stock's link with its company name under it, left-aligned also in a stacked
// table's card (whose cells align right).
export function StockName({ symbol, name }: { symbol: string; name: string | null }) {
  return (
    <span className="block min-w-0 text-left">
      <Link href={`/stocks/${encodeURIComponent(symbol)}`} className="font-semibold hover:underline">
        {symbol}
      </Link>
      {name && <span className="block truncate text-xs text-muted">{name}</span>}
    </span>
  );
}
