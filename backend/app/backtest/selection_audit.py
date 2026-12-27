"""Symmetric block splits of comparable archived strategies before the holdout.

Descriptive selection instability, not a new strategy test. The folds overlap.
Rank by compounded growth (sum of daily log returns on equal dates across peers).
"""

import argparse
import json
from collections import Counter
from datetime import date
from itertools import combinations
from math import fsum, isclose, log
from pathlib import Path
from statistics import median

from app.backtest.archive_audit import level


def split_scores(
    returns: dict[str, list[float]], blocks: int = 8
) -> tuple[int, int, int, Counter[str]]:
    if blocks not in (4, 6, 8, 10, 12) or len(returns) < 2:
        raise ValueError("Need at least two strategies and 4, 6, 8, 10 or 12 blocks")
    n = len(next(iter(returns.values())))
    if n < blocks or any(len(v) != n for v in returns.values()):
        raise ValueError("Need aligned observations in every block")
    scores = {
        name: [fsum(v[i * n // blocks : (i + 1) * n // blocks]) for i in range(blocks)]
        for name, v in returns.items()
    }
    below = tied = skipped = 0
    winners: Counter[str] = Counter()
    for chosen in combinations(range(blocks), blocks // 2):
        left = {k: fsum(v[i] for i in chosen) for k, v in scores.items()}
        top = max(left.values())
        best = [k for k, v in left.items() if isclose(v, top, abs_tol=1e-12)]
        if len(best) != 1:
            skipped += 1
            continue
        winner = best[0]
        winners[winner] += 1
        right = {k: fsum(v[i] for i in range(blocks) if i not in chosen) for k, v in scores.items()}
        middle = median(right.values())
        if isclose(right[winner], middle, abs_tol=1e-12):
            tied += 1
        elif right[winner] < middle:
            below += 1
    return below, tied, skipped, winners


def cohort(folder: Path, fingerprint: str) -> dict[str, list[float]]:
    runs = json.loads((folder / "runs.json").read_text(encoding="utf8"))
    curves = json.loads((folder / "equity.json").read_text(encoding="utf8"))
    group = [r for r in runs if r["fingerprint"] == fingerprint]
    if len(group) < 2 or len({r["holdout_start"] for r in group}) != 1:
        raise ValueError("Need at least two runs with a common data fingerprint and holdout")
    end = date.fromisoformat(group[0]["holdout_start"])
    result: dict[str, list[float]] = {}
    calendar: list[date] = []
    for run in group:
        name = run["strategy_version"]
        matches = [c for c in curves if c["id"] == run["id"]]
        if name in result or len(matches) != 1 or matches[0]["strategy_version"] != name:
            raise ValueError("Duplicate or mismatched strategy")
        rows = [r for r in matches[0]["equity"] if date.fromisoformat(r["date"]) < end]
        dates = [date.fromisoformat(r["date"]) for r in rows]
        if (
            not dates
            or dates != sorted(set(dates))
            or dates[0].isoformat() != run["oos_start"]
            or (calendar and dates != calendar)
        ):
            raise ValueError("Test dates must be unique, increasing and identical")
        calendar = dates
        equity = [log(level(r["equity"])) for r in rows]
        result[name] = [equity[i] - equity[i - 1] for i in range(1, len(equity))]
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("fingerprint")
    args = parser.parse_args()
    returns = cohort(args.folder, args.fingerprint)
    print(f"{len(returns)} peers, {len(next(iter(returns.values())))} pre-holdout returns each")
    for n in (4, 6, 8, 10, 12):
        below, tied, skipped, winners = split_scores(returns, n)
        total = winners.total()
        print(f"{n} blocks: below median {below}/{total}, at median {tied}, skipped ties {skipped}")
        if n == 8:
            print("Selection counts", dict(winners))


if __name__ == "__main__":
    main()
