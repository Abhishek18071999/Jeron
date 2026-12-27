"""Read-only audit of archived India equity curves. No database or network."""

import argparse
import csv
import json
import math
from datetime import date
from pathlib import Path
from typing import Any


def level(value: object) -> float:
    number = float(str(value))
    if not math.isfinite(number) or number <= 0:
        raise ValueError(f"Invalid equity or benchmark level: {value}")
    return number


def read_tri(path: Path) -> dict[date, float]:
    result: dict[date, float] = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            day = date.fromisoformat(row["date"])
            if day in result:
                raise ValueError(f"Duplicate TRI date: {day}")
            result[day] = level(row["close"])
    return result


def compare(
    rows: list[dict[str, Any]], holdout: date, tri: dict[date, float] | None = None
) -> list[list[str]]:
    days = [date.fromisoformat(row["date"]) for row in rows]
    if days != sorted(set(days)):
        raise ValueError("Dates must be unique and increasing")
    split = next((i for i, d in enumerate(days) if d >= holdout), len(days))
    if split < 2 or split == len(days):
        raise ValueError("Need test and holdout observations")
    curves = [[level(row[k]) for row in rows] for k in ("equity", "sweep", "benchmark")]
    if tri is not None:
        missing = set(days).difference(tri)
        if missing:
            raise ValueError(f"Missing TRI date: {min(missing)}")
        curves.append([level(tri[d]) for d in days])
    result = []
    for phase, start, end in (("test", 0, split - 1), ("holdout", split - 1, len(days) - 1)):
        years = (days[end] - days[start]).days / 365.25
        rates = [100 * ((c[end] / c[start]) ** (1 / years) - 1) for c in curves]
        result.append(
            [
                phase,
                str(days[start]),
                str(days[end]),
                *(f"{r:.2f}" for r in rates),
                f"{rates[0] - rates[-1]:.2f}",
            ]
        )
    return result


def audit(folder: Path, tri: dict[date, float] | None) -> list[list[str]]:
    runs = json.loads((folder / "runs.json").read_text(encoding="utf-8"))
    curves = json.loads((folder / "equity.json").read_text(encoding="utf-8"))
    metadata = {r["id"]: r for r in runs}
    if (
        not runs
        or len(metadata) != len(runs)
        or len(curves) != len(runs)
        or set(metadata) != {c["id"] for c in curves}
    ):
        raise ValueError("Missing or duplicate run IDs")
    output = [
        [
            "strategy",
            "phase",
            "base_close",
            "end",
            "strategy_with_interest_cagr_pct",
            "index_sweep_cagr_pct",
            "stored_benchmark_cagr_pct",
            *(["tri_cagr_pct"] if tri is not None else []),
            "strategy_minus_tri_pp" if tri is not None else "strategy_minus_stored_pp",
        ]
    ]
    for curve in curves:
        run = metadata[curve["id"]]
        rows = curve["equity"]
        if (
            curve["strategy_version"] != run["strategy_version"]
            or not rows
            or rows[0]["date"] != run["oos_start"]
            or rows[-1]["date"] != run["data_end"]
        ):
            raise ValueError(f"Curve does not match metadata for run {run['id']}")
        for row in compare(rows, date.fromisoformat(run["holdout_start"]), tri):
            output.append([run["strategy_version"], *row])
    return output


def main() -> None:
    import sys

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--tri", type=Path)
    args = parser.parse_args()
    try:
        output = audit(args.folder, read_tri(args.tri) if args.tri else None)
    except (ValueError, KeyError, TypeError, OSError) as error:
        parser.error(str(error))
    csv.writer(sys.stdout, lineterminator="\n").writerows(output)


if __name__ == "__main__":
    main()
