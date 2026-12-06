"""NSE's delivery position for the stock page (docs/plans/delivery-v1.md): how much of
each day's volume was delivered rather than squared off the same day."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.data import store
from app.data.delivery import summarize
from app.db import get_session

router = APIRouter(tags=["delivery"])
SessionDep = Annotated[Session, Depends(get_session)]
# The 120-session average and a margin.
SESSIONS = 130


class DeliveryDayOut(BaseModel):
    day: date
    pct: float


class StockDelivery(BaseModel):
    latest_day: date | None
    latest_pct: float | None
    avg20_pct: float | None
    avg120_pct: float | None
    days: list[DeliveryDayOut]


def _pct(value: float | None) -> float | None:
    return None if value is None else round(100 * value, 1)


@router.get("/stocks/{symbol}/delivery")
def stock_delivery(symbol: str, session: SessionDep) -> StockDelivery:
    symbol = symbol.strip().upper()
    s = summarize(store.symbol_delivery(session, symbol, SESSIONS))
    return StockDelivery(
        latest_day=s.latest_day,
        latest_pct=_pct(s.latest),
        avg20_pct=_pct(s.avg20),
        avg120_pct=_pct(s.avg120),
        days=[DeliveryDayOut(day=d, pct=round(100 * v, 1)) for d, v in s.days],
    )
