"""The US instance's read-only views for the web app's US pages (US5; decision
0021). Only the US instance answers them: on India's API they are 404, so a page can
never show India's data as the US's."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session
from app.markets import Market
from app.us_overview import latest_scan, overview

router = APIRouter(prefix="/us")


def _us_only() -> None:
    if get_settings().market != Market.US:
        raise HTTPException(404, "Not the US instance (JERON_MARKET=us)")


@router.get("/overview", dependencies=[Depends(_us_only)])
def us_overview(session: Annotated[Session, Depends(get_session)]) -> dict[str, Any]:
    return overview(session)


@router.get("/scan", dependencies=[Depends(_us_only)])
def us_scan(session: Annotated[Session, Depends(get_session)], limit: int = 600) -> dict[str, Any]:
    return latest_scan(session, limit=max(1, min(limit, 1000))) or {}


@router.get("/portfolio", dependencies=[Depends(_us_only)])
def us_portfolio_view(session: Annotated[Session, Depends(get_session)]) -> dict[str, Any]:
    from app.portfolio.us_service import us_portfolio

    return us_portfolio(session)
