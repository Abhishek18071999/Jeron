"""The US daily data-quality report (docs/plans/US1.md; spec section 2). Pure.

A day FAILs (and the US scan will not run on it) when fewer than 95% of the index's
members have a bar, or the S&P 500 or VIX close is missing. It WARNs on thinner
coverage (below 99%), moves over 20% with no split, zero volume and closes unchanged
for 5 sessions. Free data has no second source, so the spec's 0.5% cross-check cannot
run; the report says so without changing the status.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from app.enums import QualityStatus

COVERAGE_FAIL = 0.95
COVERAGE_WARN = 0.99
BIG_MOVE = 0.20
STALE_SESSIONS = 5
REQUIRED_INDICES = ("S&P 500", "VIX")


@dataclass(frozen=True)
class DayBar:
    close: float
    volume: int
    prev_close: float | None
    split: bool  # a split or reverse split on this day
    unchanged_sessions: int  # sessions in a row with this same close, this day included


def report(
    day: date,
    members: set[str],
    bars: Mapping[str, DayBar],
    indices: Mapping[str, float | None],
) -> tuple[QualityStatus, dict[str, Any]]:
    have = members & bars.keys()
    coverage = len(have) / len(members) if members else 0.0
    missing_indices = [name for name in REQUIRED_INDICES if indices.get(name) is None]
    big_moves = {}
    for s in sorted(have):
        b = bars[s]
        if b.prev_close and not b.split:
            move = b.close / b.prev_close - 1
            if abs(move) > BIG_MOVE:
                big_moves[s] = round(move, 4)
    zero_volume = sorted(s for s in have if bars[s].volume == 0)
    stale = sorted(s for s in have if bars[s].unchanged_sessions >= STALE_SESSIONS)
    problems, warnings = [], []
    if coverage < COVERAGE_FAIL:
        problems.append(f"only {coverage:.1%} of the {len(members)} members have a bar")
    elif coverage < COVERAGE_WARN:
        warnings.append(f"{coverage:.1%} of the {len(members)} members have a bar")
    if missing_indices:
        problems.append(f"no close for {', '.join(missing_indices)}")
    if big_moves:
        warnings.append(f"{len(big_moves)} moves over {BIG_MOVE:.0%} with no split")
    if zero_volume:
        warnings.append(f"{len(zero_volume)} bars with zero volume")
    if stale:
        warnings.append(f"{len(stale)} closes unchanged for {STALE_SESSIONS} sessions")
    status = (
        QualityStatus.FAIL if problems else QualityStatus.WARN if warnings else QualityStatus.PASS
    )
    details: dict[str, Any] = {
        "market": "us",
        "members": len(members),
        "with_bar": len(have),
        "coverage": round(coverage, 4),
        "missing": sorted(members - bars.keys())[:50],
        "big_moves": big_moves,
        "zero_volume": zero_volume,
        "stale": stale,
        "indices": {k: v for k, v in indices.items()},
        "problems": problems,
        "warnings": warnings,
        "second_source": "none: free data only, so the 0.5% cross-check is not run",
    }
    return status, details
