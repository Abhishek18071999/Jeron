"""What this instance is: its market and the market's basics (decision 0021). The web
app reads it to label every page with its market, currency and time zone."""

from fastapi import APIRouter
from pydantic import BaseModel

from app.config import get_settings

router = APIRouter()


class Instance(BaseModel):
    market: str
    name: str
    currency: str
    currency_symbol: str
    timezone: str
    exchanges: list[str]
    session_open: str
    session_close: str
    benchmark_index: str


@router.get("/instance")
def instance() -> Instance:
    p = get_settings().profile
    return Instance(
        market=p.market.value,
        name=p.name,
        currency=p.currency,
        currency_symbol=p.currency_symbol,
        timezone=p.timezone,
        exchanges=list(p.exchanges),
        session_open=f"{p.session_open:%H:%M}",
        session_close=f"{p.session_close:%H:%M}",
        benchmark_index=p.benchmark_index,
    )
