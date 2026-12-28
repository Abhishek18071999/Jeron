"""Like-for-like working capital diagnostics, independent of trading scores."""

from collections.abc import Sequence
from datetime import date

from app.fundamentals.score import Quarter, ttm, units_mismatch


def review(rows: Sequence[Quarter], day: date) -> tuple[list[str], list[str]]:
    notes: list[str] = []
    warnings: list[str] = []
    if not rows or rows[-1].financial:
        return notes, warnings
    i = next((j for j in reversed(range(len(rows))) if rows[j].current_assets is not None), None)
    if i is None:
        return notes, warnings
    q = rows[i]
    if (
        (day - q.period_end).days not in range(401)
        or q.financial
        or q.consolidated != rows[-1].consolidated
    ):
        return notes, warnings
    if (
        q.current_assets is not None
        and q.current_assets >= 0
        and q.current_liabilities is not None
        and q.current_liabilities > 0
    ):
        notes.append(
            f"{q.period_end} current ratio: {q.current_assets / q.current_liabilities:.2f}x."
        )
    history = rows[max(0, i - 7) : i + 1]
    if len(history) != 8 or any(
        r.financial or r.consolidated != q.consolidated or units_mismatch(r) for r in history
    ):
        return notes, warnings
    prior = history[-5]
    if (prior.period_end.month, prior.period_end.day) != (
        q.period_end.month,
        q.period_end.day,
    ) or prior.period_end.year + 1 != q.period_end.year:
        return notes, warnings
    sales, base = ttm(history, "revenue"), ttm(history, "revenue", 4)
    if sales is None or base is None or min(sales, base) <= 0:
        return notes, warnings
    for label, new, old in (
        ("Current trade receivables", q.receivables, prior.receivables),
        ("Inventory", q.inventory, prior.inventory),
    ):
        if new is None or old is None or old <= 0 or new < 0:
            continue
        change = 100 * (new / old - 1)
        revenue = 100 * (sales / base - 1)
        line = f"{q.period_end} {label} {change:+.1f}% YoY vs trailing sales {revenue:+.1f}%."
        if change > 0 and change - revenue >= 20 - 1e-9:
            warnings.append(line + " Check the filing for collection or stocking changes.")
        else:
            notes.append(line)
    return notes, warnings
