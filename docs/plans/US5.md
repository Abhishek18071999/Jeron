# US5: US web pages and alerts

Status: built on branch `claude/upbeat-ride-rvipjl`. Decision 0021: the US pages read
only the US instance's API, never India's.

## Scope (built)
### Backend
- `app/us_overview.py` gathers, from the US database:
  - the latest data report;
  - the latest US scan;
  - active paper accounts;
  - the latest day's research signals;
  - the newest backtest per US strategy, with its gates and Gate T;
  - the baseline sentence.
- `GET /us/overview` and `GET /us/scan` (`app/api/us.py`). They answer only in the US
  instance (404 on India's API) and are behind the API token like every route.
- **The US daily summary** (`app/alerts/us_format.py`, pure):
  - data status and coverage, the scan's top five, the research signals and the paper
    accounts, in dollars;
  - it always ends with the free-data and baseline line.
  - `alerts` (US) sends it once per day (key `us-digest:<date>`) on the US instance's
    own channels, set by `JERON_US_TELEGRAM_*`. Without a channel set up it is printed.
  - The US scheduler sends it at `JERON_US_SCHEDULE_ALERTS`, 21:30 ET: 08:00 IST in
    winter and 07:00 in summer, so it arrives in the Indian morning.

### Web
- **India | USA switch** in the header (`MarketSwitch`, `src/components/nav.tsx`). US
  pages have their own navigation (`US_NAV`: Today, Stocks, Research; three tabs on
  phones). India's stock search and command palette show on India's pages only
  (`IndiaOnly`), so a search never mixes markets.
- **Pages:**
  - `/us`: the US session clock in New York and IST time
    (`src/lib/us-format.ts usSession`, NYSE holidays mirrored in `us-holidays.ts`);
  - the free-data and baseline notice;
  - data, scan, signals and paper stats;
  - the top of the scan;
  - research signals and paper accounts.
  - `/us/stocks`: the whole ranked scan, and what was left out and why.
  - `/us/research`: saved US backtest runs with gates and Gate T, and the three
    studies' headline results.
- **Dollars everywhere** (`usd`); no rupee appears on a US page.
- **Separate connection:** `src/lib/us.ts` reads `JERON_API_URL_US` and
  `JERON_US_API_TOKEN`. When the US instance isn't running, the pages say how to start
  it.
- **Empty states** on US pages don't point to India's Setup page (`EmptyState`
  `setup={false}`).
- **Compose:** the web service gets `JERON_API_URL_US=http://backend-us:8000` and the US
  token.
- **CI:** with the US profile up, `/us` and `/us/research` render through the web app.

## Checked
- `npm run typecheck`, `npm run lint`, `npm test` (28, including
  `us-format.test.ts`: dollars, the session clock across a weekend, a holiday and
  daylight saving) and `npm run build`.
- Local end to end: the US API on the real local US database (2025-11-28 scan) behind
  the built web app. Screenshots taken at desktop and phone widths: the scan's top ten,
  WARN data at 493/503 members, empty states for signals and paper.

## Out of scope
- Real US positions, exits and the broker import (US7).
- A US stock page with a chart: the scan list links nowhere yet.
