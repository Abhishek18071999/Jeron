"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

// Seven places: what to do today, the four trading sections, a stock, my money, my
// record, lessons, and the research behind it all. Research pages (scanner, backtests, paper, compare, data, spot check) sit
// under one item.
export const RESEARCH_PATHS = ["/research", "/setup", "/scanner", "/backtests", "/paper", "/compare", "/data", "/spot-check"];

type Item = { href: string; label: string; match: (path: string) => boolean; icon: React.ReactNode };

const icon = (d: string) => (
  <svg viewBox="0 0 24 24" aria-hidden="true" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
    <path d={d} />
  </svg>
);

const starts = (path: string, prefix: string) => path === prefix || path.startsWith(`${prefix}/`);

export const NAV: Item[] = [
  { href: "/", label: "Today", match: (p) => p === "/", icon: icon("M4 11l8-7 8 7v8a1 1 0 0 1-1 1h-4v-6h-6v6H5a1 1 0 0 1-1-1z") },
  { href: "/trade", label: "Trade", match: (p) => starts(p, "/trade"), icon: icon("M3 17l6-6 4 4 8-8M15 7h6v6") },
  { href: "/stocks", label: "Stocks", match: (p) => ["/stocks", "/watchlist", "/plan"].some((r) => starts(p, r)), icon: icon("M4 19V9M10 19V5M16 19v-7M22 19H2") },
  { href: "/portfolio", label: "Portfolio", match: (p) => starts(p, "/portfolio"), icon: icon("M3 8h18v11a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1zM8 8V5a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v3M3 13h18") },
  { href: "/journal", label: "Journal", match: (p) => starts(p, "/journal"), icon: icon("M6 3h11a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zM8 7h6M8 11h6M8 15h4") },
  { href: "/learn", label: "Learn", match: (p) => starts(p, "/learn"), icon: icon("M2 7l10-4 10 4-10 4zM6 9v5c0 2 3 3.5 6 3.5s6-1.5 6-3.5V9M22 7v6") },
  { href: "/research", label: "Research", match: (p) => RESEARCH_PATHS.some((r) => starts(p, r)), icon: icon("M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4") },
];

// The US instance's pages (decision 0021): a separate set, never mixed with India's.
export const isUs = (path: string) => starts(path, "/us");

export const US_NAV: Item[] = [
  { href: "/us", label: "Today", match: (p) => p === "/us", icon: icon("M4 11l8-7 8 7v8a1 1 0 0 1-1 1h-4v-6h-6v6H5a1 1 0 0 1-1-1z") },
  { href: "/us/stocks", label: "Stocks", match: (p) => starts(p, "/us/stocks"), icon: icon("M4 19V9M10 19V5M16 19v-7M22 19H2") },
  { href: "/us/portfolio", label: "Portfolio", match: (p) => starts(p, "/us/portfolio"), icon: icon("M3 8h18v11a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1zM8 8V5a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v3M3 13h18") },
  { href: "/us/research", label: "Research", match: (p) => starts(p, "/us/research"), icon: icon("M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4") },
];

const navFor = (path: string) => (isUs(path) ? US_NAV : NAV);

// India | USA: which market's pages you're on, always visible.
export function MarketSwitch() {
  const path = usePathname();
  const us = isUs(path);
  const pill = (active: boolean) =>
    `rounded-md px-2 py-0.5 text-xs font-semibold transition-colors ${active ? "bg-accent text-accent-fg" : "text-muted hover:text-fg"}`;
  return (
    <div role="group" aria-label="Market" className="flex items-center gap-0.5 rounded-lg border border-line p-0.5">
      <Link href="/" aria-current={!us ? "page" : undefined} className={pill(!us)} title="India: NSE, rupees, IST">
        India
      </Link>
      <Link href="/us" aria-current={us ? "page" : undefined} className={pill(us)} title="USA: NYSE and Nasdaq, dollars, New York time">
        USA
      </Link>
    </div>
  );
}

// Children shown on India's pages only (the stock search and palette are India's).
export function IndiaOnly({ children }: { children: React.ReactNode }) {
  return isUs(usePathname()) ? null : <>{children}</>;
}

export function TopNav() {
  const path = usePathname();
  return (
    <nav aria-label="Main" className="hidden items-center gap-1 md:flex">
      {navFor(path).map((item) => {
        const active = item.match(path);
        return (
          <Link
            key={item.href}
            href={item.href}
            aria-current={active ? "page" : undefined}
            className={`rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${
              active ? "bg-surface-2 text-fg" : "text-muted hover:text-fg"
            }`}
          >
            {item.label}
          </Link>
        );
      })}
    </nav>
  );
}

// Phones: a fixed tab bar at the bottom, in thumb reach.
export function TabBar() {
  const path = usePathname();
  return (
    <nav
      aria-label="Main"
      className="fixed inset-x-0 bottom-0 z-40 border-t border-line bg-surface/95 backdrop-blur md:hidden"
      style={{ paddingBottom: "env(safe-area-inset-bottom)" }}
    >
      <ul className={`mx-auto grid max-w-lg ${isUs(path) ? "grid-cols-4" : "grid-cols-7"}`}>
        {navFor(path).map((item) => {
          const active = item.match(path);
          return (
            <li key={item.href}>
              <Link
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={`flex flex-col items-center gap-0.5 py-2 text-[0.68rem] font-medium ${
                  active ? "text-accent" : "text-muted"
                }`}
              >
                {item.icon}
                {item.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
