"""The v2 US factor portfolios (docs/plans/us-strategies-v2.md): fully invested, monthly,
with a hold buffer. Pure: they read a `Market`'s ranks and run on `us_rotation`.
Research only, never saved as runs.
"""

from dataclasses import dataclass, field

import numpy as np

from app.backtest.features import Array
from app.backtest.market import Market
from app.backtest.strategies_us import most_traded_vol_rank
from app.backtest.us_rotation import Prices


def market_prices(m: Market, cash_rate: Array, withheld_pct: float = 25.0) -> Prices:
    """A `Market` as `us_rotation.Prices`. Prices are carried forward from a stock's
    last session, so a stock whose data stops (delisted, acquired) is valued and sold at
    its last close; on a day with no bar, the open is the last close. Dividends are made
    gross again (the market credits them net of the US tax withheld; `us_rotation`
    withholds itself)."""
    close = np.full(m.close.shape, np.nan)
    open_ = np.full(m.close.shape, np.nan)
    for s in range(len(m.symbols)):
        last = np.nan
        for t in range(len(m.days)):
            c, o = m.close[s, t], m.open[s, t]
            if np.isnan(c):
                close[s, t] = open_[s, t] = last
            else:
                close[s, t] = c
                open_[s, t] = c if np.isnan(o) else o
                last = c
    dividend = np.nan_to_num(m.dividend) / (1 - withheld_pct / 100)
    return Prices(list(m.days), list(m.symbols), open_, close, dividend, cash_rate)


@dataclass
class RankedPortfolio:
    """Each rebalance: keep holdings whose rank still passes `keep`; fill the free
    places with the best-ranked stocks not held, up to `places`, each at `weight`.
    `higher_is_better`: momentum (True) or calm (False). A rank of NaN (out of the
    universe, no data) never passes. One instance per run: it remembers its holdings."""

    rank: Array
    higher_is_better: bool
    keep: float
    places: int
    weight: float
    held: set[int] = field(default_factory=set)

    def __call__(self, prices: Prices, t: int) -> dict[int, float]:
        r = self.rank[:, t]

        def passes(i: int) -> bool:
            v = r[i]
            if np.isnan(v):
                return False
            return bool(v >= self.keep) if self.higher_is_better else bool(v <= self.keep)

        kept = {i for i in self.held if passes(i)}
        ranked = [int(i) for i in np.flatnonzero(~np.isnan(r)) if int(i) not in kept]
        ranked.sort(key=lambda i: (-r[i] if self.higher_is_better else r[i], i))
        new = ranked[: max(0, self.places - len(kept))]
        self.held = kept | set(new)
        return {i: self.weight for i in sorted(self.held)}


# momentum-us-v2: the 20 leaders, kept while in the top half.
MOMENTUM_V2_PLACES = 20
MOMENTUM_V2_KEEP = 0.50
MOMENTUM_V2_BAND = 0.05
# low-vol-us-v2: the 50 calmest of the 500 most traded, kept while in the calmest 30%.
LOW_VOL_V2_PLACES = 50
LOW_VOL_V2_KEEP = 0.30
LOW_VOL_V2_BAND = 0.02


def momentum_v2(m: Market) -> RankedPortfolio:
    if m.mom_rank is None:
        raise ValueError("momentum-us-v2 needs the market's mom_rank")
    return RankedPortfolio(
        m.mom_rank, True, MOMENTUM_V2_KEEP, MOMENTUM_V2_PLACES, 1 / MOMENTUM_V2_PLACES
    )


def low_vol_v2(m: Market) -> RankedPortfolio:
    return RankedPortfolio(
        most_traded_vol_rank(m), False, LOW_VOL_V2_KEEP, LOW_VOL_V2_PLACES, 1 / LOW_VOL_V2_PLACES
    )
