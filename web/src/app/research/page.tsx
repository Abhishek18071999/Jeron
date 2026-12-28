import { LocalReview } from "@/components/local-review";
import { Universe } from "@/components/universe";
import type { Candidate } from "@/lib/universe";
import { getJson } from "@/lib/api";
import { GrowthScreen } from "@/components/growth-screen";
import Link from "next/link";

import { Page, PageHeader } from "@/components/ui";

const PAGES = [
  { href:"/research?growth=market", title:"Market discovery",
    text:"Screen every stock in the latest India scan for growth, peer comparisons and accounting warnings." },
  {
    href: "/research?growth=1",
    title: "Long-term discovery",
    text: "Compare watchlist growth, operating cash, filing warnings and institutional ownership.",
  },
  {
    href: "/setup",
    title: "Setup",
    text: "What Jeron has set up by itself, what it's doing now, file uploads and the few things only you can do.",
  },
  {
    href: "/scanner",
    title: "Scanner",
    text: "Today's universe ranked by the technical score, with every component explained.",
  },
  {
    href: "/backtests",
    title: "Backtests",
    text: "Out-of-sample, after-cost report cards per strategy, and whether each passed the bar.",
  },
  {
    href: "/research/strategies",
    title: "Strategies and evidence",
    text: "Every strategy version ever tried, its status, how strong its evidence is, and its paper health.",
  },
  {
    href: "/paper",
    title: "Paper trading",
    text: "One account per strategy version, replayed daily; where signals come from.",
  },
  {
    href: "/paper/performance",
    title: "Paper performance",
    text: "The 90+ score stocks and every strategy on paper: journal, returns, what failed and why, and proposals tested on unseen data.",
  },
  {
    href: "/compare",
    title: "Backtest vs paper vs real",
    text: "Does each strategy behave live as it did in the backtest? Gates, ranges and causes of drift.",
  },
  {
    href: "/data",
    title: "Data quality",
    text: "Coverage, the daily quality report and whether the scan was allowed to run.",
  },
  {
    href: "/spot-check",
    title: "Spot check",
    text: "Raw vs adjusted prices and indicators for any stock and date, to compare with your broker.",
  },
];

export default async function Research({ searchParams }: { searchParams: Promise<{ growth?: string }> }) {
  const { growth } = await searchParams;
  if (growth === "market") {
    const report = await getJson<{day:string; rows:Candidate[]}>("/research/discovery");
    return <Page>
      <PageHeader title="Market discovery" subtitle="India · latest scan universe · alphabetical order" />
      {report.ok ? <Universe key={report.data.day} {...report.data} /> : <p>{report.error}</p>}
      <Link href="/research" className="underline">All research</Link>
    </Page>;
  }
  if (growth && /^[1-9][0-9]{0,5}$/.test(growth)) return <Page>
    <PageHeader title="Long-term discovery" subtitle="Watchlist order · six stocks per page · check dates before comparing." />
    <GrowthScreen page={Number(growth)} />
  </Page>;
  return (
    <Page>
      <PageHeader
        title="Research"
        subtitle="The evidence behind every signal: how stocks are found, tested and checked."
      />
      <LocalReview mode="documents" />
      <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {PAGES.map((p) => (
          <li key={p.href}>
            <Link
              href={p.href}
              className="block h-full rounded-xl border border-line bg-surface p-4 transition-colors hover:border-line-strong hover:bg-surface-2"
            >
              <span className="font-semibold">{p.title}</span>
              <span className="mt-1 block text-sm text-muted">{p.text}</span>
            </Link>
          </li>
        ))}
      </ul>
    </Page>
  );
}
