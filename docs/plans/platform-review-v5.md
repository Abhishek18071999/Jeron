# platform-review-v5: what Jeron is missing, and what would make it better

Date: 2026-12-26. Asked by Abhishek: "check what all things should be there which is not
in the app and what all improvements can be there to make it the best."

**How this was checked.**
- The brief (`docs/spec.md`) compared with the code, item by item.
- Every plan's "not done" or "follow-up" list.
- The latest backtest reports.
- The app looked at as a daily user would.

Items marked **(you)** need Abhishek's decision, approval or money first (spec section 0,
rule 6). Everything else can be built with the data Jeron already collects.

**Where Jeron stands.** The core is complete:
- data you can trust;
- the scan and the backtester with walk-forward and evidence ratings;
- paper trading, the journal, exits, the risk guardrails;
- the web app with login, Telegram alerts, backups;
- the separate US instance;
- company intelligence (`company-intel-v1`).

Two strategies pass all seven section 6 checks with strong evidence (`fip-momentum-v1`,
`value-trend-v1`). What is missing is mostly around the edges: some data the brief asked
for, the account's cash, and running when the laptop is off.

## A. In the brief, not built yet

| # | Brief | Status | What it needs |
|---|---|---|---|
| A1 | Daily FII/DII cash flows (section 2, regime and flows) | Not built | **(you)** A source: NSE serves it only on www.nseindia.com, which turns scripts away; NSDL publishes daily FPI data. Context for the briefing, not a signal. |
| A2 | Promoter holding and pledge trend; the hard reject "pledge above 25% or rising sharply" (section 3) | Not built; fund-v1 says so on every stock | **(you)** Quarterly shareholding filings. The brief allows a screener CSV export as a first step. Pledges are a classic Indian blow-up risk, so this is the most valuable data gap. |
| A3 | Valuation against the sector (section 2: P/E and EV/EBITDA vs the stock's own 5 years *and* vs its sector) | Own history built; sector comparison not | Nothing new: fund-v1's P/E and each stock's industry are stored. |
| A4 | "A few RSS feeds" after exchange announcements (section 2, news) | Not built | **(you)** Which feeds. Headlines and links only, for copyright. |
| A5 | A broker API for daily and live data (section 2: Kite Connect or another, "ask me which") | Not built | **(you)** The broker. It blocks several things: live R-multiples on the dashboard (section 9), the live pre-open check, holdings sync and, later, intraday. |
| A6 | Strategy Lab (section 9) | Partly. Reports, registry and status are on the web; research runs only from the command line. | A page that shows each strategy's rules, report and status, and queues a backtest of an untested version. Pre-registration stays the rule. |
| A7 | A small cloud VM in Mumbai, "later" (section 10) | Not done; decision 0012 lists what must come first (https, a `Secure` cookie) | **(you)** A VM's monthly cost, or an always-on mini PC at home. Until then, the evening run and alerts wait until the laptop wakes (the catch-up then runs them). |

## B. Correctness and safety: the most important improvements (no new data)

1. **Deposits and withdrawals in the journal.** The account's equity is worked out from
   a fixed `JERON_CAPITAL` (`portfolio/calc.py` says so). Adding money looks like profit
   and taking money out looks like a loss. The drawdown brake and the paper-first line
   (spec section 5) read that equity, so a withdrawal can trip them falsely and a deposit
   can hide a real drawdown. Fix:
   - a cash-movements table, with fills;
   - equity, peak and drawdown from them;
   - time-weighted return and XIRR for the real account.
2. **Holdings check against the broker.** Import Zerodha Console's holdings CSV and list
   every difference from the journal: a missed fill, a demerger's new shares, a bonus not
   yet restated. A journal that drifts silently feeds wrong heat, stops and tax notes.
3. **Encrypted backups.** The nightly dump holds the journal, plans and settings. When
   `JERON_BACKUP_DIR` is a cloud-synced folder (as the runbook suggests), the cloud
   provider can read it. Encrypt each dump (e.g. `age`) with a key kept off the machine.
   The weekly restore check must decrypt first.
4. **Login attempt limits.** The login (password + TOTP) allows unlimited tries. On your
   own computer that is a small risk. Before any cloud move it is not: slow down after
   failures and lock for a while after many.
5. **Browser tests in CI.** CI checks pages with `curl`. This session found two layout
   bugs on phones by hand (cards whose parts sat side by side), which a browser test would
   have caught. A few Playwright checks on desktop and phone would cover:
   - login;
   - Today;
   - a stock page;
   - the journal form;
   - the trade plan;
   - the new pages.

## C. Better decisions (no new data)

6. **Valuation against the sector** (A3): P/E percentile within the industry on the
   stock page and Compare.
7. **Alert rules beyond a price.** For example:
   - "tell me when ABC's score passes 90";
   - "when it makes a 52-week high";
   - "when it closes below its 50-day average";
   - "when an insider buys".
   These are end-of-day checks on the watchlist, each sent once, like today's price
   alerts.
8. **Test the new intelligence as a strategy, when there is history.**
   - Decision 0011's path: pre-register "insider cluster buying", "block buying by a
     fund" and "a strongly good order win", and backtest each once a year of deals and
     insider trades is stored.
   - Until then they stay information.
   - A reminder can go on the Setup page when the history is long enough.
9. **Global cues in the morning briefing**, as context only, not a signal: the S&P 500's
   close, crude oil, USD/INR and the US 10-year yield. All are on Yahoo, already Jeron's
   second source.
10. **Weekly candles on the stock chart**, for the positional and long-term tiers, which
    think in weeks.
11. **"Your stocks" on Today and the Portfolio page**, matching the daily summary's new
    section: dates ahead, insider trades, deals and news for each holding.
12. **Tax exports for the CA.** A financial year's capital gains statement (short and long
    term, lot by lot, with charges) in the shape of the return's schedules. Also the
    journal as CSV.
13. **Dividends received.** Record dividends, with the TDS deducted, from the ex-dates
    Jeron already stores and the shares held on them. They belong in total return and in
    the tax statement.

## D. Bigger upgrades that need you first

14. **A broker API** (A5). The single biggest upgrade for daily use:
    - live prices and R-multiples;
    - a stop alert during the day instead of the evening after;
    - holdings sync (making B2 automatic);
    - a GTT check.
    Kite Connect is the brief's first choice (a paid plan). Some brokers offer free APIs to
    their own customers, so check current terms. Orders stay manual (section 12).
15. **Always on** (A7): a VM in Mumbai or a home mini PC, reached with https behind a
    private tunnel (e.g. Tailscale or Cloudflare Tunnel). It needs B4 first.
16. **Shareholding and pledges** (A2), **FII/DII flows** (A1), **news feeds** (A4).
17. **The US instance**, where these decisions are pending:
    - SEC contact line;
    - broker;
    - US Telegram chat and capital;
    - Gate T approval;
    - paid survivorship-free data, if US stocks are to be traded rather than researched;
    - a tax adviser on an Ireland-domiciled S&P 500 fund.
    Also check the rupee rate for US tax. `docs/plans/US7.md` names the RBI reference
    rate, but Rule 115 of the Income-tax Rules points to SBI's telegraphic-transfer buying
    rate; the tax adviser should confirm before rupee figures are built.

## E. Small fixes found on the way

- `docs/plans/fundamentals-fetch-v1.md` says `fundamentals-fetch` "is not scheduled". The
  autopilot now runs it every day (`app/autopilot.py`), so update the note.
- `app/fundamentals/health.py` is still unverified on the half-yearly balance sheets
  that `fundamentals-fetch` stores (the same plan's note). A check on a few real filings
  would settle it.

## F. Not to add (the brief's rules, still right)

- Automatic order placement (section 12).
- F&O, shorts, or intraday without intraday data (section 1).
- An LLM choosing trades or giving prices and targets (section 3; decision 0016 built
  the narrow "explain this stock" instead).
- Tips, chat rooms or a public track record (section 13: only if going public, with SEBI
  registration).

## Suggested order

1. **B1 to B5**: cash movements, the holdings check, encrypted backups, login limits,
   browser tests. They make what exists correct and safe.
2. **C6, C7, C9 to C13**: they use data Jeron already has.
3. **The (you) items**, as Abhishek decides: the broker API first, since it unlocks the
   most.
