"""Application settings, read from environment variables (see .env.example)."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.markets import Market, MarketProfile, profile_for


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="JERON_", extra="ignore")

    # Which market this instance serves: "in" (India, NSE) or "us" (NYSE, Nasdaq). Each
    # market is its own instance with its own database (decision 0021); the database
    # records its market and an instance of the other market refuses to use it
    # (app/markets/guard.py).
    market: Market = Market.IN
    database_url: str = "postgresql+psycopg://jeron:jeron@localhost:5432/jeron"
    # Comma-separated origins allowed to call the API from a browser.
    cors_origins: str = "http://localhost:3000"
    # The web app sends this as a bearer token (app/api/security.py). Empty: the API
    # takes requests from any local process, as before.
    api_token: str = ""
    # Where the token is kept when JERON_API_TOKEN is empty: made there on first start,
    # read by the web app (Docker Compose shares the folder). Empty with no token: the
    # API is open, for a development run (`uvicorn` by hand).
    api_token_file: str = ""
    # Host names the API answers to, against DNS rebinding. "backend" is the Docker
    # Compose service name; "testserver" is Starlette's test client. "*" allows any.
    allowed_hosts: str = "localhost,127.0.0.1,backend,testserver"
    timezone: str = "Asia/Kolkata"
    # Downloaded exchange files are kept here, unchanged, so history can be re-read.
    data_dir: str = "data"
    # Files dropped here (or uploaded on the Setup page) are imported by the scheduler
    # (app/autopilot.py); Docker Compose maps it to the `imports` folder next to it.
    imports_dir: str = "imports"
    # The backup service's folder as the backend sees it (read only; Docker Compose mounts
    # it at /backups), for the Setup page and the pre-open check (app/backups.py). Empty:
    # not checked. `backup_dir` is the folder on the computer, shown to the owner.
    backups_mount: str = ""
    backup_dir: str = ""
    # Seconds between requests, to stay polite to NSE and Yahoo.
    nse_request_interval: float = 1.0
    yahoo_request_interval: float = 0.5
    # Risk manager (spec section 5). Paper accounts keep the values they opened with.
    capital: float = Field(default=1_000_000.0, gt=0)
    risk_pct: float = Field(default=1.0, ge=0.5, le=2.0)
    max_positions_swing: int = Field(default=5, ge=1)
    max_positions_positional: int = Field(default=8, ge=1)
    max_positions_invest: int = Field(default=15, ge=1)
    sector_cap_pct: float = Field(default=30.0, gt=0, le=100)
    # The real account's guardrails in the trade plan (app/plan/calc.py). 0 turns one off.
    daily_loss_limit_pct: float = Field(default=2.0, ge=0, le=100)
    weekly_loss_limit_pct: float = Field(default=4.0, ge=0, le=100)
    max_entries_week: int = Field(default=5, ge=0)
    # True: a plan past one of the three limits above can't be saved; False: a warning.
    risk_limits_block: bool = True
    # Paper first in a drawdown (docs/plans/post-review-v2.md): from this far below the
    # account's peak, signals are paper only and a plan needs a written note. 0 = off.
    drawdown_journal_pct: float = Field(default=10.0, ge=0, le=100)
    # Where idle cash goes: off = a liquid fund (what the backtests credit), on = a Nifty
    # index fund (the backtests' cash-sweep line). An allocation choice, not an edge.
    idle_cash_in_index: bool = False
    # Alerts (M5). Telegram first; email is the backup when Telegram is not set up or a
    # send fails. Secrets only in .env, never in the repo.
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    # Send research-only signals (strategies that failed spec section 6) one by one too,
    # clearly marked. Off: they are only listed in the daily summary.
    alert_research_signals: bool = False
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = True
    alert_email_from: str = ""
    alert_email_to: str = ""
    # News labels (M6). Keys live only in .env; without one the news brain is off.
    # news_provider: "claude", "deepseek", "ollama" (Ollama Cloud) or "gemini".
    news_provider: str = "claude"
    anthropic_api_key: str = ""
    news_model: str = "claude-opus-5-5"
    deepseek_api_key: str = ""
    deepseek_model: str = "deepseek-chat"
    deepseek_base_url: str = "https://api.deepseek.com"
    ollama_api_key: str = ""
    ollama_model: str = "gemma4:31b"
    ollama_base_url: str = "https://ollama.com"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai"
    # The free tier allows 5 a minute; a paid key can go higher.
    gemini_requests_per_minute: float = Field(default=5, gt=0)
    # Monthly cap on the news labeller's estimated spend, US$ (spec section 10). The
    # labeller stops for the month once it is reached; 0 turns the cap off.
    news_monthly_budget_usd: float = Field(default=20.0, ge=0)
    # Where the web app is, for links in alerts.
    web_url: str = "http://localhost:3000"
    # When the scheduler runs the jobs (HH:MM, IST, weekdays that trade).
    schedule_preopen: str = "08:30"
    schedule_daily: str = "16:00"
    # The daily run again, only if the day's data had not arrived at the first try.
    schedule_daily_retry: str = "19:00"
    # The dead-man's switch (app/alerts/watchdog.py): by this time the daily summary
    # must have gone out, or one alert says it didn't.
    schedule_watchdog: str = "19:45"
    # The US instance's daily run and its retry (HH:MM, New York time; docs/plans/US1.md).
    us_schedule_daily: str = "18:30"
    us_schedule_daily_retry: str = "22:00"
    # The US daily summary on Telegram: 21:30 ET is 08:00 IST in winter, 07:00 in summer,
    # so it arrives in the Indian morning, not at night.
    us_schedule_alerts: str = "21:30"
    # On start, the US scheduler backfills an empty database and runs a missed daily
    # (app/us_scheduler.py). Off in CI, so the smoke test never downloads history.
    us_catch_up: bool = True
    # SEC EDGAR asks every client to name itself with a contact ("Name email"). Empty:
    # EDGAR is off (US6). Set only by Abhishek, in .env.
    us_sec_user_agent: str = ""
    # Called when the daily run finishes, for an outside monitor that alerts when the
    # ping doesn't come (e.g. a healthchecks.io check URL). Empty: off.
    heartbeat_url: str = ""

    @property
    def profile(self) -> MarketProfile:
        return profile_for(self.market)

    @property
    def telegram_ready(self) -> bool:
        return bool(self.telegram_bot_token and self.telegram_chat_id)

    @property
    def news_ready(self) -> bool:
        if self.news_provider == "deepseek":
            return bool(self.deepseek_api_key)
        if self.news_provider == "ollama":
            return bool(self.ollama_api_key)
        if self.news_provider == "gemini":
            return bool(self.gemini_api_key)
        return bool(self.anthropic_api_key)

    @property
    def email_ready(self) -> bool:
        return bool(self.smtp_host and self.alert_email_to)

    @property
    def allowed_host_list(self) -> list[str]:
        return [h.strip().lower() for h in self.allowed_hosts.split(",") if h.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
