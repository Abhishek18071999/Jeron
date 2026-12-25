"""The US daily summary message (US5; decision 0021). Pure: it formats
`app.us_overview.overview`'s dict, nothing else. Dollars, New York dates, and the
research-only label on free data are always in it. With real positions (US7), a
position below its stop and a lot near its 24-month mark are named."""

from typing import Any

FOOTER = (
    "Free data (survivorship-biased): every US result and signal is research only. "
    "Baseline: a broad S&P 500 fund held more than 24 months."
)


def _money(value: float | None) -> str:
    return "-" if value is None else f"${value:,.0f}"


def summary_text(o: dict[str, Any], top: int = 5) -> str:
    lines = ["🇺🇸 Jeron USA"]
    data = o.get("data")
    if data is None:
        lines.append("No US data yet: the first backfill hasn't finished.")
        return "\n".join([*lines, "", FOOTER])
    lines.append(
        f"{data['date']} (New York close): data {data['status'].upper()}, "
        f"{data['with_bar']}/{data['members']} S&P 500 members"
    )
    lines += [f"- {p}" for p in data.get("problems", [])]
    lines += [f"- {w}" for w in data.get("warnings", [])]
    scan = o.get("scan")
    if scan is None or scan["date"] != data["date"]:
        lines.append("Scan: not run for this day.")
    elif scan["status"] != "ok":
        lines.append("Scan blocked: " + "; ".join(scan.get("reasons", [])))
    else:
        best = ", ".join(f"{r['symbol']} {r['score']:.0f}" for r in scan["rows"][:top])
        lines.append(f"Scan: {scan['universe_size']} stocks; top: {best}")
    signals = o.get("signals") or {}
    rows = signals.get("rows") or []
    if signals.get("date") == data["date"] and rows:
        names = ", ".join(sorted({r["ticker"] for r in rows}))
        lines.append(f"Research signals ({len(rows)}): {names}")
    else:
        lines.append("No new research signals.")
    for pos in o.get("positions") or []:
        if pos.get("action", "hold") != "hold":
            # My real US positions (US7): the stop rule, sell at the next open.
            lines.append(
                f"⚠ {pos['symbol']}: closed at ${pos['last_close']:,.2f}, below the stop "
                f"${pos['stop']:,.2f}: sell at the next open."
            )
    lines += [f"Tax: {n}" for n in o.get("tax_soon") or []]
    for a in o.get("paper") or []:
        ret = a.get("return_pct")
        lines.append(
            f"Paper {a['strategy_version']}: {_money(a.get('equity'))}"
            + ("" if ret is None else f" ({ret:+.1f}%)")
            + f", {a.get('open_positions') or 0} open"
        )
    return "\n".join([*lines, "", FOOTER])
