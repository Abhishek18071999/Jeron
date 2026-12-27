import Link from "next/link";
import { getJson, type Watchlist, type StockFundamentals, type StockShareholding } from "@/lib/api";
import { CompanyReview } from "./company-review";

export async function GrowthScreen({ page }: { page: number }) {
  const watch = await getJson<Watchlist>("/watchlist");
  if (!watch.ok) return <p>{watch.error}</p>;
  const symbols = [...new Set(watch.data.items.map(i => i.ticker))];
  const start = (page - 1) * 6;
  const cards = await Promise.all(symbols.slice(start, start + 6).map(async ticker => {
    const root = "/stocks/" + encodeURIComponent(ticker);
    const [f,h] = await Promise.all([getJson<StockFundamentals>(root + "/fundamentals"),
      getJson<StockShareholding>(root + "/shareholding")]);
    return <CompanyReview key={ticker} ticker={ticker} f={f.ok ? f.data : null} h={h.ok ? h.data : null} />;
  }));
  return <>
    <div className="flex flex-wrap gap-4 text-sm">
      <Link href="/research" className="underline">All research</Link>
      <Link href="/watchlist" className="underline">Edit watchlist</Link>
      {page > 1 && <Link href={"/research?growth=" + (page-1)}>← Previous</Link>}
      {start + 6 < symbols.length && <Link href={"/research?growth=" + (page+1)}>Next →</Link>}
    </div>
    {cards.length ? cards : <p>No watchlist stocks on this page.</p>}
  </>;
}
