# US8: Hardening the US instance

Status: built on branch `claude/upbeat-ride-rvipjl`. US instance only (decision 0021).

## Scope (built)
- **Dead-man's switch:** `watchdog` (US) sends one alert (`us-late:<date>`) on the US
  channels when the newest session whose data should be ready has no quality report.
  The US scheduler runs it at 23:30 ET on NYSE trading days, after the 18:30 run and
  the 22:00 retry.
- **Heartbeat:** the US `daily` pings `JERON_HEARTBEAT_URL` (Compose maps
  `JERON_US_HEARTBEAT_URL` to it) after any run that isn't a FAIL. It is a second outside
  check, separate from India's.
- **Backups:** `backup-us` (US0) dumps `jeron_us` nightly into `backups-us/` and
  test-restores weekly. `GET /us/overview` now carries the folder's health
  (`app/backups.py`), and the US Today page shows it, in red when something needs
  fixing.
- **A fresh install sets itself up:** the US scheduler's start-up catch-up now runs
  the first `backtest` after the backfill and the first daily run when none is stored,
  so paper trading starts without a command.
- **Runbook:** `docs/runbook.md`'s US section covers:
  - starting and stopping, and the first start;
  - the schedule;
  - the US kill switch;
  - what to do on the 23:30 alert or a FAILed report;
  - the separate Telegram chat;
  - the trade import;
  - backups and the restore drill with `db-us`;
  - the second heartbeat.

## Tests
- `tests/test_us_pipeline.py`: the watchdog job on trading days only; the catch-up
  backfill, daily and first backtest.
- `tests/test_us_pipeline_db.py::test_us_watchdog_says_when_the_day_has_no_report`.
