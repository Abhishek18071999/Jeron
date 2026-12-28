# Local research inputs and working capital

Under Research, choose a text-based PDF or UTF-8 transcript. PDF.js reads pages
in this tab using the worker copied from the pinned package during dev and build.
The keyword report lists up to 15 matching pages or lines per topic, with excerpts.
Review the original context. Scanned images require separate OCR.

Portfolio compares a full NSE snapshot with journal holdings. Use a UTF-8 CSV
headed symbol,quantity with one row per symbol and whole nonnegative quantities.
Missing symbols count as zero. Compare on the same date and corporate action basis.

Backtest detail accepts a total-return index CSV headed date,close with unique
YYYY-MM-DD dates and positive ungrouped decimal closes. Supply all strategy dates.
The holdout starts from the prior close. Results are cumulative percentage returns,
with the difference in percentage points. Verify the external source and series.

The files are processed in memory in the browser. No model call, order, persistent
import or change to positions occurs.

For nonfinancial issuers, comparison uses eight consistent quarterly filings and
the latest balance sheet up to 400 days old. Rising inventory or current trade
receivables exceeding trailing sales growth by at least 20 percentage points is a
review flag. It can change discovery warning counts. It is neither a fraud finding
nor a change to trading scores. The cutoff is exploratory.
Stock charts also accept local date,close files with comparable INR split and bonus adjustments. Values differing by more than 0.5% of the file close are listed. Check symbol identity and adjustment conventions manually.
