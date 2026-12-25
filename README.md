# Jeron

A personal research and decision-support tool for Indian equities (NSE/BSE): it
scans the market, backtests every rule honestly, proposes trades with a full risk
plan, and journals the results. Decision support, not investment advice.

The full brief is in [docs/spec.md](docs/spec.md).

## Run it on your computer

You need [Git](https://git-scm.com/downloads) and
[Docker Desktop](https://www.docker.com/products/docker-desktop/).

```sh
git clone https://github.com/Abhishek18071999/Jeron.git
cd Jeron
cp .env.example .env        # Windows: copy .env.example .env
docker compose up --build
```

Open http://localhost:3000. The page shows whether the backend and database are
running. Stop with Ctrl+C; your data is kept in a Docker volume.

### Log in

Jeron stays locked until the login is set up (password + a 6-digit code from an
authenticator app such as Google Authenticator):

```sh
docker compose run --rm backend python -m app.cli auth-setup
```

Paste the three lines it prints into `.env`, add the account to your authenticator app
with the setup key it shows, then `docker compose up -d`. A login lasts 30 days per
device; Log out is on the Settings page. Changing the password or key logs out every
device.

The third line, `JERON_API_TOKEN`, is what the web app sends the backend API, so no
other program on the computer (and no web page using DNS rebinding) can read or change
your journal through it. Without it the backend makes a token on its first start and
the web app reads it from a Docker volume only the two share, so the API is never left
open; set your own only if you want to call the API yourself (`docker compose run --rm
backend python -m app.cli api-token` makes one). The Setup page says which is in use.

### Backups

The `backup` service saves the database every night after 02:00 IST to `backups/`
(the newest 14 are kept). Set `JERON_BACKUP_DIR` in `.env` to a synced folder (Google
Drive, iCloud) to keep a copy off this computer. One backup now:
`docker compose exec backup sh /backup.sh now`. Restoring is in `backup/backup.sh`.

## Load market data

**You don't have to.** While Jeron runs, its scheduler sets itself up: it downloads the
price history, reads the company announcements, imports the bundled quarterly results
(2016 to 2024), labels news when a key is set, and backtests every strategy. The
**Setup** page (Research > Setup) shows what is done, what is running and the few things
only you can do (API keys and the Telegram bot in `.env`). Files from nseindia.com or
Kite (newer results, deals, insider trades, a tradebook) can be uploaded there or copied
into the `imports` folder; Jeron recognises each by its columns.

The steps below do the same by hand. With Jeron running, open a second terminal in the
`Jeron` folder.

1. Download NSE's price history since 2016 (about 1.5 hours; if it stops, run it
   again and it continues where it left off):
   ```sh
   docker compose exec backend python -m app.cli backfill --start 2016-01-01
   ```
2. Fetch the second source for cross-checking (a few minutes):
   ```sh
   docker compose exec backend python -m app.cli crosscheck --start 2016-01-01
   ```
3. Build the data-quality reports:
   ```sh
   docker compose exec backend python -m app.cli quality
   ```
4. Download NSE's index closes, security lists (price bands, GSM) and the Nifty 500
   list, which the scanner needs (about 20 minutes from mid-2024; use
   `--start 2016-01-01` later for full backtest history, about an hour):
   ```sh
   docker compose exec backend python -m app.cli lists --start 2024-06-01
   ```
   If you loaded prices before M2, re-read the saved NSE files once so splits written
   as "FV SPLT FRM RS 10 TO 1" are picked up (uses the files already downloaded):
   ```sh
   docker compose exec backend python -m app.cli backfill --start 2016-01-01 --force
   ```
5. Run the scan for the newest trading day (well under a minute):
   ```sh
   docker compose exec backend python -m app.cli scan
   ```
6. Every trading day after 7 pm IST, bring everything up to date and scan:
   ```sh
   docker compose exec backend python -m app.cli daily
   ```
   You don't need to run this yourself: the `scheduler` service runs it at 16:00 IST on
   trading days (and the weekly summary after the week's last session), plus the
   pre-open check at 08:30 IST. Start Jeron once with `docker compose up -d`; every
   service restarts with Docker. For that to survive a reboot, turn on Docker Desktop's
   "Start Docker Desktop when you sign in", and keep the computer awake at those times
   (a run up to an hour late still happens). See what ran with
   `docker compose logs scheduler`.
7. Optional, to exclude ASM stocks: on nseindia.com open Surveillance > ASM, download
   the list as CSV into the `Jeron` folder, then
   ```sh
   docker compose cp asm.csv backend:/tmp/asm.csv
   docker compose exec backend python -m app.cli asm-import /tmp/asm.csv
   ```
   Until then the Scanner page notes that ASM stocks are not excluded.

Then open http://localhost:3000/scanner for the day's ranked stocks,
http://localhost:3000/data for the quality reports and
http://localhost:3000/spot-check to compare any stock and date with your broker's
chart. "Give me 20 stock-dates to check" picks a sample for you.

## Layout

- `backend/`: Python API, database schema and migrations, market-data code
- `web/`: Next.js web app
- `docs/spec.md`: what Jeron must do; `docs/plans/`: one plan per milestone;
  `docs/decisions/`: why things are the way they are
