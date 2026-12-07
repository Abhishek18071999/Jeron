# fundamentals-in-strategies-v1, multifactor-v1 and delivery-v1 (docs/plans/): run the
# new versions and their parents on the same market, read-only (nothing is stored), and
# write results.json beside this folder. From backend/, with the install's database:
#   JERON_DATABASE_URL=postgresql+psycopg://jeron:jeron@localhost:5432/jeron \
#     uv run python ../docs/backtests/fundamentals-in-strategies-v1/scripts/compare.py
# Add --no-dsr to skip the deflated Sharpe against every variant (slow).
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

sys.path.insert(0, ".")
from app.backtest.job import load_inputs, missing_inputs  # noqa: E402
from app.backtest.market import build_market  # noqa: E402
from app.backtest.stats import daily_rate, daily_returns, deflated_sharpe  # noqa: E402
from dataclasses import replace  # noqa: E402

from app.backtest.market import Regime  # noqa: E402
from app.backtest.strategies import ACCUMULATION, STRATEGIES, _uptrend  # noqa: E402

# delivery-v1's comparison: accumulation-v1's rule without the delivery condition. Not a
# strategy, never stored; counted as a trial below.
BASELINE = replace(
    ACCUMULATION,
    key="accumulation-baseline",
    version="accumulation-baseline",
    name="10-week high in an uptrend, no delivery condition",
    condition=lambda m, p: (m.close > m.prior_high_50)
    & _uptrend(m)
    & m.regime_is(Regime.BULL, Regime.SIDEWAYS),
)
ALL = {**STRATEGIES, BASELINE.key: BASELINE}
from app.backtest.walkforward import all_trial_sharpes, evaluate  # noqa: E402

PAIRS = [
    ("momentum", "momentum-quality"),
    ("results-drift", "earnings-drift"),
    ("accumulation-baseline", "accumulation"),
]
OTHERS = ["multifactor", "fip-momentum", "value-trend", "quality-trend", "rs-pullback"]
out_dir = Path(__file__).resolve().parent.parent
started = time.perf_counter()

with Session(create_engine(os.environ["JERON_DATABASE_URL"])) as s:
    m = build_market(load_inputs(s, None, None, log=print))
print(f"market: {len(m.symbols)} stocks, {m.days[0]} to {m.days[-1]}", flush=True)
if m.fund_score is not None:
    known = np.isfinite(m.fund_score) & m.universe
    for year in sorted({d.year for d in m.days}):
        cols = [t for t, d in enumerate(m.days) if d.year == year]
        share = known[:, cols].sum() / max(m.universe[:, cols].sum(), 1)
        q = 0.0
        if m.quality_rank is not None:
            q = np.isfinite(m.quality_rank[:, cols]).sum() / max(m.universe[:, cols].sum(), 1)
        print(f"  {year}: fund-v1 known for {100 * share:.0f}%, quality rank for {100 * q:.0f}%")

keys = [k for pair in PAIRS for k in pair] + OTHERS
results, curves = {}, {}
for key in keys:
    strategy = ALL[key]
    missing = missing_inputs(m, strategy)
    if missing:
        print(f"{key}: skipped, {missing}", flush=True)
        continue
    mark = time.perf_counter()
    ev = evaluate(m, strategy)
    sm = ev.summary
    oos, ho = sm["out_of_sample"], sm["holdout"]
    results[key] = {
        "version": strategy.version,
        "live_eligible": ev.live_eligible,
        "oos_trades": oos["trades"],
        "oos_curve": oos["curve"],
        "benchmark": oos["benchmark"],
        "by_year": {k: [v["expectancy_r"], v["trades"]] for k, v in oos["by_year"].items()},
        "by_regime": {k: [v["expectancy_r"], v["trades"]] for k, v in oos["by_regime"].items()},
        "holdout_trades": ho["trades"],
        "holdout_curve": ho["curve"],
        "gates": [(g["label"], g["value"], g["passed"]) for g in sm["gates"]],
        "rating": sm["confidence"]["evidence"]["rating"],
        "checks": [
            (c.get("label"), c.get("value"), c.get("passed"))
            for c in sm["confidence"]["evidence"]["checks"]
        ],
        "deflated_sharpe_own": oos["deflated_sharpe"],
        "periods": sm["periods"],
        "fingerprint": ev.fingerprint,
    }
    ho_start = sm["periods"]["holdout"][0]
    curves[key] = (
        np.array([float(p["equity"]) for p in ev.equity]),
        np.array([float(p["equity"]) for p in ev.equity if p["date"] < ho_start]),
    )
    o, h = oos["trades"], ho["trades"]
    print(
        f"{strategy.version}: {o['trades']} trades {o['expectancy_r']}R PF {o['profit_factor']}"
        f" CAGR {oos['curve']['cagr']} DD {oos['curve']['max_drawdown_pct']} Sharpe"
        f" {oos['curve']['sharpe']} | holdout {h['trades']} trades {h['expectancy_r']}R PF"
        f" {h['profit_factor']} return {ho['curve']['total_return']} | gates"
        f" {sum(g['passed'] for g in sm['gates'])}/{len(sm['gates'])} | rating"
        f" {sm['confidence']['evidence']['rating']} ({time.perf_counter() - mark:.0f} s)",
        flush=True,
    )

# Correlation of daily returns over the whole stored curve.
names = list(curves)
n = min(len(c) for c, _ in curves.values())
rets = {k: daily_returns(curves[k][0][:n]) for k in names}
results["_correlation"] = {
    a: {b: round(float(np.corrcoef(rets[a], rets[b])[0, 1]), 3) for b in names} for a in names
}

if "--no-dsr" not in sys.argv:
    usable = [st for st in ALL.values() if not missing_inputs(m, st)]
    trials = all_trial_sharpes(m, usable)
    print(f"deflated Sharpe against all {len(trials)} variants", flush=True)
    for key, (_, pre) in curves.items():
        dsr = deflated_sharpe(daily_returns(pre) - daily_rate(6.5), trials)
        results[key]["deflated_sharpe_all"] = round(float(dsr), 4)
        results[key]["trials_all"] = len(trials)
        print(f"  {key}: {dsr:.4f}", flush=True)

(out_dir / "results.json").write_text(json.dumps(results, indent=1, default=str))
print(f"wrote {out_dir / 'results.json'} in {time.perf_counter() - started:.0f} s")
