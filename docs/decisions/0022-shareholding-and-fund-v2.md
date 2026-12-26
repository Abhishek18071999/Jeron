# 0022: Shareholding patterns, point in time, and fund-v2's pledge reject

Date: 2026-12-26. Status: accepted (the gap-closing brief's Priority 1; Abhishek approved
the plan, `docs/plans/shareholding-v1.md`, with its thresholds).

**Question.** The spec's fundamental brain has a hard reject for "pledge > 25% or rising
sharply" (section 3). It never ran: Jeron didn't load shareholding filings. Decision 0011
had found them reachable only on www.nseindia.com, which turned scripts away.

**What changed.**
- NSE's shareholding list (`api/corporate-share-holdings-master`) now answers the
  project's `Fetcher` at its usual pace, as the integrated filing list does for
  `fundamentals-fetch`.
- Each filing links SEBI's shareholding-pattern XBRL on NSE's archive host, from the June
  2018 quarter. No new vendor: both hosts are NSE's.
- Checked on real filings of GMR Airports, Tata Power, Suzlon and Adani Enterprises,
  2016 to 2026.

**Decision.**
1. **Stored point in time.** Each filing gets a row in `shareholding_filings`, keyed by
   NSE's record id and broadcast time. Rows are added, never changed. A filing is known
   from its broadcast; the backtester uses it from the next session (as results filings).
   - A revision replaces the original in NSE's list, carrying the revision's broadcast
     time. So a quarter read only from the list is known from its revision: late, never
     early. The daily fetch stores originals as they come, and revisions later as new
     rows.
   - Companies also file within 10 days of a capital change, dated that day. Those
     figures are the newest, but they are not quarters (`history.is_quarter_end`).
2. **Percentages as SEBI defines them.** They are worked out from share counts, on SEBI's
   base (A+B+C2): every share except those underlying depository receipts.
   - The filed percentages check them; a filing that disagrees with NSE's list or doesn't
     add up is stored with its problems and never scored.
   - Suzlon, whose GDRs are a custodian's holding, showed why the base matters: on all
     shares its promoters held 19.79%, on SEBI's base 19.82%, NSE's figure.
3. **Pledges against the promoters' own holding.** This is the usual reading of
   "pledged promoter shares" and the spec's 25%.
   - Newer filings separate pledges from other encumbrances. Older ones file only
     "pledged or otherwise encumbered", which is then the measure, and every figure says
     which basis it is on.
   - The share of *all* shares is always shown beside it, never instead: the two are
     routinely confused. For GMR Airports' September 2026 quarter they are 16.47% and
     11.12%.
4. **fund-v2 = fund-v1's points + the pledge rejects:**
   - **more than 25%** of the promoters' shares pledged;
   - **or the pledge up 10 percentage points or more** of the promoters' holding against
     the quarter about a year earlier, like with like ("rising sharply" made exact).
   With no shareholding known for a stock, fund-v2 rejects nothing and says pledges
   weren't checked.
5. **Who uses fund-v2:**
   - **Uses it:** the stock page and Compare.
   - **Keeps fund-v1:** the two strategies registered on it (`quality-trend-v1` and
     `momentum-quality-v1`, the only ones that read `Market.fund_score`). Their stored runs
     keep their meaning.
   - **Adopting it:** a strategy uses fund-v2 only in a new, pre-registered version.
6. **The backtester gets the data, no strategy uses it yet.** `Market.pledge_pct`,
   `promoter_change` and `institution_change` are None unless shareholding is loaded, so
   no golden number moves.

**Why these thresholds.** 25% is the spec's own number. Ten points in a year separates a
promoter steadily borrowing against the stake (the pattern before forced selling) from
the small quarter-to-quarter changes most pledged companies show. Both are information
first: the stock page shows the flags at lower levels (any pledge above 25%, a rise of 2
points, promoters selling in 3 of 4 quarters, institutions down 3 points), and only these
two reject.

**Not decided here.**
- Whether any strategy should use pledge, promoter or institutional trends. That needs a
  pre-registered plan and backtest each.
- SEBI's Regulation 31 pledge disclosures, which are timelier than the quarterly pattern.
  They are for Priority 5's red-flag monitor.
