# 0020: The daily run starts at 16:00 IST, the retry at 19:00

Date: 2026-12-04. Status: accepted.

**Decision.** The scheduler's `daily` job runs at 16:00 IST on trading days instead of
19:00 (`JERON_SCHEDULE_DAILY`), and `daily-retry` at 19:00 instead of 21:30
(`JERON_SCHEDULE_DAILY_RETRY`). The pre-open check (08:30) and the watchdog (19:45) are
unchanged. Both times remain settings in `.env`.

**Why.** The market closes at 15:30. Waiting until 19:00 left most of the evening between
the close and the signals, the summary and the trade plans. An earlier run gives more
time to read the day's signals and plan the next morning's orders.

**What it costs.** NSE does not always publish the bhavcopy and the PR bundle by 16:00.
On those days the 16:00 run loads nothing new, sends the one "data has not arrived"
alert (`app/alerts/late.py`), and the retry runs it again. The retry moves from 21:30 to
19:00 so that a late day still has its signals by about the old time rather than later.
The watchdog at 19:45 now follows the retry, so it still alerts only when both runs
missed.

**What does not change.** `due_session` already makes every run name the newest session
whose daily time has passed. From 16:00 that is today's session, which has closed. A
run missed while the computer was off still runs on waking, or through `catch_up`, for
the evening it missed.
