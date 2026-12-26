# company-intel-v1: who is buying, what the news says, what companies plan

Status: built on branch `claude/upbeat-ride-rvipjl`. India (NSE) only; the US instance
is untouched (decision 0021).

Checked:
- Backend: `tests/test_intel.py` (7 tests) and `tests/test_intel_db.py` (4).
- Web: `src/lib/intel.test.ts` (4).
- By hand: a scratch database with sample deals, insider trades, labelled news, board
  meetings and ex-dates, viewed in Chromium on desktop and phone. The three pages and the
  stock page card render with no browser errors.

**Asked (Abhishek, 2026-12-25).** "Future plans, insider trades, bulk and block deals,
news based positive and negative company wise", and anything else that makes Jeron
better.

**What was already there.** Each stock's page shows its bulk and block deals, its
insider trades (decision 0011) and its announcements with the news brain's label
(sentiment -2 to +2 and a reason, decision 0012). The pre-open check lists results and
ex-dates ahead for open positions. What was missing is the view across companies (who is
buying, which companies have the best and worst news), the company's own stated plans,
the calendar ahead, and telling me when any of this touches a stock I hold or watch.

**Data.** Nothing new is downloaded. Everything below reads tables the daily job already
fills:
- `deals`: bulk and block deals, from NSE's archive every day;
- `insider_trades`: SEBI PIT disclosures, imported from NSE's CSV;
- `announcements` and `news_labels`: the PR bundle's `an` file and its labels;
- `board_meetings`: the `bm` file, with meetings ahead;
- `corporate_actions` (source `nse`): the `bc` file, with ex-dates ahead.

## Rule: information, not a signal

As in decision 0011, nothing here changes a score, signal, strategy or plan. Spec section 6
asks for a backtest before anything affects a trade. "Promoters buying on the market",
"a block sale by a large holder" and "a strongly good order win" can each become a
pre-registered strategy later, once enough history is stored. They are shown as facts,
dated, with their source.

## Scope

1. **Big money** (`app/intel/money.py`, pure; `GET /deals/market?days=30`; web
   `/stocks/money`):
   - stocks with the largest net buying and net selling in bulk and block deals;
   - firms that bought and sold the same stock on the same day are left out, using
     `deals.parties`, the stock page's own rule;
   - the largest single deals by those that kept the shares;
   - insider buying on the market: rupee value, the number of people buying, and
     **cluster buying**, two or more different insiders buying in the window;
   - promoter selling on the market;
   - ESOPs, gifts and off-market transfers are counted, never summed;
   - coverage: the days of deals and insider trades stored.
2. **News pulse** (`app/intel/pulse.py`, pure; `GET /news/pulse?days=30`; web
   `/stocks/news`):
   - companies ranked by the news brain's score (the same `news_score`, 50 = neutral);
   - the most positive and most negative, each with its counts of good and bad
     announcements and its strongest item and reason;
   - filters by event type and by holdings and watchlist;
   - **the market's verdict** beside each strongest item: the stock's move against the
     Nifty 500 from the close before the announcement to the close of the session after
     it. A fact about the past, to check the label against. None when a split or bonus
     falls inside that span, or prices are missing.
3. **Plans and dates ahead** (`app/intel/plans.py`, pure; `GET /stocks/{symbol}/plans`,
   `GET /calendar?days=30`; a card on the stock page, web `/stocks/calendar`):
   - **What the company said it will do**: the last year's announcements whose NSE
     subject is a plan, in five groups:
     - growth: capacity addition, start of production, product launch;
     - orders and partners: orders, agreements, MoUs, tie-ups;
     - deals: acquisition, merger, scheme of arrangement, joint venture, sale,
       restructuring;
     - capital: fund raising, QIP, preferential issue, buyback, bonus, split, dividend;
     - outlook: investor presentations, business updates, analyst meets.
     Each item shows the news brain's label where there is one.
   - **Dates ahead**: board meetings, their purpose read into results, dividend, fund
     raising, buyback, bonus or split; and ex-dates (dividend with its amount, split,
     bonus, rights).
   - The market-wide calendar covers Nifty 500 members by default and marks the stocks
     I hold or watch.
4. **Your stocks** (`app/intel/watch.py`, pure): a section in the daily summary for the
   stocks I hold (open journal positions) and watch. It covers the day's:
   - insider trades on the market;
   - bulk and block deals by firms that kept the shares;
   - news labelled good or bad;
   - results and ex-dates in the next 5 sessions.
   It is part of the one summary message, so it adds no new alert to read.

## Tests

- `tests/test_intel.py` (pure):
  - same-day traders left out, net buying and selling by stock, biggest deals;
  - insider cluster and promoter selling, with off-market trades counted, not summed;
  - pulse ranking, counts and strongest items;
  - the market's verdict, including a split inside the span;
  - plan groups from subjects and from text prefixes;
  - meeting purposes, the calendar's dates and order;
  - the your-stocks lines.
- `tests/test_intel_db.py`: the four routes on stored rows, and the summary section.

## Not done

- **Shareholding patterns** (FII, DII, mutual fund and promoter holdings by quarter).
  NSE serves them only from www.nseindia.com, which turns scripts away (decision 0011).
  It needs a source Abhishek approves.
- **Automatic insider trades.** NSE's PIT list is only on www.nseindia.com, so they stay
  a CSV import (`deals-import`, or a file dropped in `imports/`). BSE's API is another
  free source, to add only with Abhishek's approval.
- **The US equivalents.** SEC Form 4 insider trades and 8-K news for S&P 500 companies
  need EDGAR, which is off until `JERON_US_SEC_USER_AGENT` is set (docs/plans/US6.md).
