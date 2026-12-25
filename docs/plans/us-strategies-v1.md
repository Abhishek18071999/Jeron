# US strategies v1: five families, registered before any US data is read

Status: pre-registered on 2026-12-25, before any US price was downloaded or any run on
US data. The rules below are unchanged since. First result: the sector-trend study,
`docs/backtests/us-sector-trend-v1/report.md`. It failed Gate T: after Indian tax,
$10,000 became $36,327 against SPY's $58,685. It is research only. Free-data stock study
(amendment 1): `docs/backtests/us-stocks-v1/report.md`, survivorship-biased research
only. Out of sample 2013-2024, momentum-us-v1 made 0.2% a year (2 of 7 gates) and
low-vol-us-v1 4.2% (5 of 7), against the S&P 500's 13.6%. Both fail Gate T. Asked for by Abhishek ("make best strategies for the US stock market").
Market: the US instance only (decision 0021); nothing here is evidence for India, and
India's results are not evidence for these.

## The honest starting point
US large-company stocks are the most heavily researched and most competitive market in
the world. Published edges there are smaller and decay after publication (McLean and
Pontiff 2016 find anomaly returns fall by about a third after they are published).
And for Abhishek, as an Indian resident, a sale within 24 months is taxed at his income
slab, about 30%. A sale after 24 months is taxed at 12.5%. So the real test of every
strategy below is not "does it make money" but:

> **Does it leave more money, after costs and after Indian tax, than buying an S&P 500
> fund once and holding it?**

If none does, Jeron says so, and the US section's answer is to hold the fund. That is a
result, not a failure.

## Families, in build order
Each one starts from a documented effect (post-review-v2's idea-first rule), has one
grid point (nothing to tune), and is fixed now. A change after seeing any result is a
new version (`-v2`). The US multiple-testing count starts at these 5 variants.

### 1. `sector-trend-us-v1`: sector funds with a trend filter (invest)
**Why.** Industry momentum (Moskowitz and Grinblatt 1999): industries that rose most over
the past months keep leading for a while. The trend filter (Faber 2007): an asset below
its 10-month (about 200-session) average is avoided, which in past bear markets moved
money to cash early. Sector funds have two advantages for Abhishek: they do not
disappear like delisted stocks (no survivorship bias, so a free price source is honest
here) and they trade rarely.

**Rules.**
- Universe: the SPDR Select Sector funds listed that day with at least 252 sessions of
  history: XLB, XLE, XLF, XLI, XLK, XLP, XLU, XLV, XLY (from December 1998), XLRE (from
  October 2015), XLC (from June 2018).
- Rebalance at the close of the first session of each month; trades fill at the next
  session's open.
- Score: the average of the 63-, 126- and 252-session total returns (dividends
  included), using closes up to the rebalance day.
- Hold the 4 best-scoring funds. A fund is held only if its close is above its
  200-session simple average. Each held fund is 25% of the account. A slot with no fund
  sits in cash, earning the 13-week Treasury bill rate.
- Sells before buys. A fund kept from last month is topped up or trimmed to 25% only
  when it is more than 5 percentage points away from 25%.
- In the engine (US3) the same entries and exits run with the invest tier's stops and
  sizing; that run is the one judged by the gates.

### 2. `momentum-us-v1`: monthly momentum leaders with a crash guard (invest)
**Why.** Stocks with the best returns over the past year, skipping the latest month,
keep outperforming for months (Jegadeesh and Titman 1993). It is one of the strongest
effects found in US stocks, but it has crashed when markets rebound sharply after a bear
market (Daniel and Moskowitz 2016). Buying no new leaders while the market is weak
avoids the worst of those crashes.

**Rules.** The momentum rank is India's `mom_rank` definition: the 12-1 return divided by
252-session volatility, as a percentile of the day's US universe (US2: common stocks,
price at least $5, 20-day median dollar volume at least $20M, point in time, delisted
stocks included). On the first session of a month, enter when the rank is at least 0.90
**and** the market is not risk-off. Risk-off means the S&P 500 is below its 200-day EMA,
or VIX is in its top tenth. Exit at the next open after a first session of a month on
which the rank is below 0.75. Invest tier, `stop_atr` 4.0.

### 3. `low-vol-us-v1`: the calmest large companies (invest)
**Why.** Calm stocks have earned as much as or more than volatile ones, with smaller
falls (Ang, Hodrick, Xing and Zhang 2006; Blitz and van Vliet 2007; Baker, Bradley and
Wurgler 2011). This is the defensive family.

**Rules.** Volatility is the standard deviation of daily returns over 252 sessions.
Rank it as a percentile among the 500 most traded stocks in the universe, by 20-day
median dollar volume. On the first session of a month, enter the calmest tenth (rank
at most 0.10). Exit at the next open after a first session of a month on which the
rank is above 0.30. Invest tier, `stop_atr` 4.0.

### 4. `earnings-drift-us-v1`: after a strongly welcomed earnings report (positional)
**Why.** Prices keep drifting in the direction of a big earnings surprise for weeks
(Bernard and Thomas 1989). The price reaction itself works as a measure of the surprise
(Brandt, Kishore, Santa-Clara and Venkatachalam 2008), so no paid analyst estimates are
needed. The drift has largely gone from the biggest stocks (Martineau 2022), so they
are excluded, and expectations are low.

**Rules.**
- Event: an 8-K with item 2.02 (results) on SEC EDGAR. The reaction day is the filing's
  session, or the next session if it was accepted after 16:00 ET.
- Reaction: the stock's return from the close before the reaction day to the close of
  the session after it, minus the S&P 500's return over the same two sessions.
- Enter at the close of the second session after the reaction day. Two conditions: the
  reaction is in the top tenth of all reactions in the past 252 sessions, and the stock
  is not in the top tenth of the universe by 20-day median dollar volume.
- Positional tier, `stop_atr` 3.0, the tier's 60-session review.

### 5. `quality-momentum-us-v1`: momentum leaders that are also profitable (invest)
**Why.** Profitable companies earn more than unprofitable ones (Novy-Marx 2013, gross
profitability; Asness, Frazzini and Pedersen 2019, quality). Momentum and quality
together have had smaller crashes than momentum alone.

**Rules.** `momentum-us-v1`'s entries, kept only when the company's gross profitability
is in the top half of the universe. Gross profitability is gross profit over the last
four quarters divided by total assets. It uses only 10-Q and 10-K figures filed on SEC
EDGAR before the day, as first reported, and a company without gross profit (most banks)
is never entered. The exit is momentum-us-v1's.

## How each is judged
1. **Spec section 6, all seven checks** on the walk-forward folds, out of sample and after
   US costs. Buy-and-hold is the S&P 500 with dividends (SPY), not the Nifty 500.
2. **Gate T (proposed; needs Abhishek's approval as a spec change for the US).** After
   costs, 25% US tax withheld on dividends, and Indian tax under today's rules, the
   strategy's ending wealth beats SPY bought once and held. SPY is sold only at the end
   and pays 12.5% long-term tax then. Gate T applies to the walk-forward's
   out-of-sample years. A strategy that passes section 6 but fails Gate T may paper-trade,
   but Jeron does not offer it for real money. It says plainly that the fund would have
   left more.
3. **Holdout.** The latest 12 months are kept untouched and read once, after each
   strategy's engine run.
4. **Survivorship.** Stock families (2 to 5) are judged only on data that includes
   delisted stocks and past index members. On a free source without them, a run is
   labelled "survivorship-biased: research only" and cannot pass.
5. **Deflated Sharpe** against the 5 US variants (more as US versions are added).

## The first study (before the engine exists)
`sector-trend-us-v1` can be studied now on free daily prices (Yahoo Finance, already the
project's second source): sector funds do not disappear, so there is no survivorship
bias. The study is a portfolio simulation of the rules above, not the engine:

- Data from the first rebalance with 252 sessions of history for the 9 original funds,
  to **2025-11-28**. Everything from December 2025 is the holdout and is not read.
- The account starts with $10,000 and $100,000 (fixed charges weigh on a small account).
- Costs: Interactive Brokers' fixed plan as the assumed broker, $0.005 per share, at
  least $1.00 and at most 1% of the trade. Sells also pay the SEC fee and the FINRA fee
  in force on each date. Slippage is 0.05% per side.
- Dividends are credited after the 25% US tax withheld for an Indian resident (W-8BEN,
  India-US treaty).
- Indian tax, estimated as the tax under today's rules (each financial year April to
  March, paid out of the account at the year's end):
  - gains on shares held 24 months or less: 30% (slab assumed);
  - longer-held shares: 12.5%, with no ₹1.25 lakh exemption (that is for Indian shares
    taxed with STT);
  - dividends: 30%, less the 25% already withheld (Form 67 credit);
  - T-bill interest: 30%;
  - losses offset gains within the year, then carry forward.
- Compared with SPY bought at the start and held. It is taxed the same way, its
  dividends reinvested at the next open, and sold at the end. Equal-weight sector funds
  held throughout are shown too, for reference.
- Reported: yearly return (CAGR), maximum drawdown, Sharpe, worst year, time invested,
  turnover, ending wealth pre-tax and after tax, and returns by period. No rule changes
  after it is read.

## What I expect, written before running
- `sector-trend-us-v1`: smaller drawdowns than SPY (2008 especially), a return close to or
  below SPY's before tax, and below SPY after Indian tax, because most of its sales
  happen within 24 months and are taxed at 30%.
- Momentum: the best long-run return of the five before tax, the largest tax drag, and
  the crash guard costs some return in V-shaped recoveries.
- Low-vol: below SPY in strong bull years, better in falls.
- Earnings drift: weak; probably fails after costs.
- If these expectations hold, the US section's best advice for real money will be an
  S&P 500 fund as the core, with at most a small slice in whichever strategy passes
  Gate T.

## Data each needs, and when it can run
| Strategy | Needs | Milestone |
|---|---|---|
| sector-trend-us-v1 | sector fund and SPY daily prices, T-bill rate | first study now; engine run US3 |
| momentum-us-v1 | survivorship-free US stock prices, S&P 500, VIX | US1 data choice, US2, US3 |
| low-vol-us-v1 | as momentum | US3 |
| earnings-drift-us-v1 | the above + EDGAR 8-K item 2.02 history | US6 |
| quality-momentum-us-v1 | the above + EDGAR quarterly financial data, as first reported | US6 |

## Amendment 1 (2026-12-25): the free-data study of the stock families
Abhishek chose free data only for now. Written and committed before any US stock price
was downloaded. It changes no rule of any strategy above; it says what the free data
can and cannot support.

- **Universe used, instead of US2's:** the S&P 500 members on each day, rebuilt from
  Wikipedia's current list and its change history. Rebuilt backwards from today, from
  1 January 2011 only. Before 2011 the change history records far fewer changes than
  the index makes (1-13 a year against 20-30), so earlier membership is not known.
  Members must also pass US2's price ($5) and 20-day median dollar volume ($20M) rules
  and have 200 sessions of history. The member count by day is reported; it should stay
  near 500.
- **Prices:** Yahoo Finance daily bars, split-adjusted, with dividends, from 4 January
  2010 to 28 November 2025. Nothing later is requested: the holdout stays unread. A
  removed member's ticker is used only if Yahoo's history covers its whole membership
  (a ticker reused by a later company is not taken as the old one). **Members whose
  data Yahoo no longer has (most acquired or failed companies) are missing.** That is
  survivorship bias, and it flatters strategies. The share of member-days with data is
  reported, and every result is labelled "survivorship-biased: research only". No
  result here can pass the gates or make a strategy live-eligible.
- **Benchmark and regime:** the S&P 500 total return index (^SP500TR) stands in for the
  Nifty 500 (buy-and-hold, regimes, relative strength). The S&P 500 price index (^GSPC)
  and VIX feed the risk-off flag that momentum-us-v1 reads.
- **Engine settings:** invest tier as registered, capital $100,000, idle cash at 1.5% a
  year (about the average T-bill rate over 2010-2025). Dividends are credited after the
  25% US tax withheld.
- **Engine costs:** the engine's cost model has percentage fields, not per-share ones. So
  the US costs are approximated as a 0.01% commission with a $1.00 minimum (IBKR's
  $0.005 a share at a $50 price), 0.0012% a side for the SEC and FINRA fees, and the US
  slippage buckets by dollar volume. The walk-forward's robustness re-runs (slippage x2,
  charges x1.5) still apply.
- **Walk-forward:** the engine's own folds on this window, with out-of-sample testing
  from about 2013. Its built-in holdout is the last 12 months of the data given
  (December 2024 to November 2025), which is not the plan's holdout.
- **Gate T:** on the out-of-sample years, the strategy's ending equity after Indian tax
  (on its own trades, with `costs_us`) is compared with SPY bought at the out-of-sample
  start and held, taxed the same way. The strategy's tax is charged at the end, not
  yearly, which slightly favours the strategy.
- **Not studied on free data:** earnings-drift-us-v1 and quality-momentum-us-v1 need SEC
  EDGAR. EDGAR asks every client to declare a contact in its User-Agent, so they wait
  until Abhishek gives one (`JERON_US_SEC_USER_AGENT`). `low-vol-us-v1`'s "500 most traded"
  is applied as written, within the S&P 500 universe.
