// How much of each day's volume was delivered (taken into demat) rather than squared off
// the same day: NSE's delivery position (docs/plans/delivery-v1.md).
import { Card, EmptyState, Stat, cli } from "@/components/ui";
import type { StockDelivery } from "@/lib/api";

const pct = (v: number | null) => (v === null ? "–" : `${v.toFixed(0)}%`);

export function DeliveryPanel({ data, error }: { data: StockDelivery | null; error?: string }) {
  if (!data) {
    return (
      <Card title="Delivery">
        <p className="text-sm text-bad">{error ?? "Not available."}</p>
      </Card>
    );
  }
  if (data.latest_day === null) {
    return (
      <Card title="Delivery">
        <EmptyState command={cli("lists --start 2016-01-01")}>
          No delivery data stored for this stock yet. The autopilot downloads NSE&apos;s history once; the
          daily job adds each day.
        </EmptyState>
      </Card>
    );
  }
  const rising = data.avg20_pct !== null && data.avg120_pct !== null && data.avg20_pct > data.avg120_pct;
  const bars = data.days.slice(-40);
  return (
    <Card
      title="Delivery"
      subtitle={`Share of the volume taken into demat rather than traded out the same day, to ${data.latest_day}.`}
    >
      <div className="grid grid-cols-3 gap-4">
        <Stat
          label="Latest day"
          value={pct(data.latest_pct)}
          help="The share of the day's traded shares that were delivered. A high share means buyers kept the shares; a low one means mostly intraday trading."
        />
        <Stat label="20-day average" value={pct(data.avg20_pct)} tone={rising ? "good" : "neutral"} />
        <Stat
          label="6-month average"
          value={pct(data.avg120_pct)}
          help="A 20-day average above the 6-month one means more of the trading is being held than usual (accumulation-v1 looks for delivered volume 1.5x its 6-month average at a 10-week high)."
        />
      </div>
      {bars.length > 5 && (
        <svg viewBox={`0 0 ${bars.length * 6} 40`} className="mt-4 h-10 w-full" role="img" aria-label="Daily delivered share">
          {bars.map((b, i) => (
            <rect key={b.day} x={i * 6} y={40 - (b.pct / 100) * 40} width={4} height={(b.pct / 100) * 40} className="fill-accent opacity-70">
              <title>{`${b.day}: ${b.pct}%`}</title>
            </rect>
          ))}
        </svg>
      )}
    </Card>
  );
}
