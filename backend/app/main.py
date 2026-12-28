from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    analytics,
    backtests,
    dashboard,
    data,
    deals,
    delivery,
    discovery,
    explain,
    fundamentals,
    health,
    instance,
    intel,
    journal,
    market,
    news,
    paper,
    plan,
    portfolio,
    scan,
    sections,
    settings,
    setup,
    shareholding,
    stocks,
    strategies,
    us,
    watchlist,
)
from app.api.security import ApiGuard, api_token
from app.config import get_settings


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Refuses to start on another market's database (decision 0021), and makes the API
    token when it is kept in a file."""
    from sqlalchemy.orm import Session

    from app.db import get_engine
    from app.markets.guard import check_database

    with Session(get_engine()) as session:
        check_database(session, get_settings().market)
    # Make the API token now (when kept in a file), before the health check passes and
    # the web app, which waits for it, reads the file.
    api_token(get_settings())
    yield


app = FastAPI(title="Jeron API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_methods=["GET"],
    allow_headers=["*"],
)
# Added last, so it runs first: unknown hosts and requests without the token stop here.
app.add_middleware(ApiGuard)
app.include_router(health.router)
app.include_router(instance.router)
app.include_router(data.router)
app.include_router(scan.router)
app.include_router(backtests.router)
app.include_router(paper.router)
app.include_router(journal.router)
# Before the dashboard's /stocks/{symbol}.
app.include_router(stocks.router)
app.include_router(explain.router)
app.include_router(deals.router)
app.include_router(delivery.router)
app.include_router(fundamentals.router)
app.include_router(discovery.router)
app.include_router(dashboard.router)
app.include_router(analytics.router)
app.include_router(market.router)
app.include_router(portfolio.router)
app.include_router(plan.router)
app.include_router(watchlist.router)
app.include_router(settings.router)
app.include_router(sections.router)
app.include_router(news.router)
app.include_router(setup.router)
app.include_router(strategies.router)
app.include_router(us.router)
app.include_router(intel.router)
app.include_router(shareholding.router)
