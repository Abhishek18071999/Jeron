// US formatting and the session clock (src/lib/us-format.ts), run with `npm test`.
import assert from "node:assert/strict";
import { test } from "node:test";

import { qualityTone, usd, usSession } from "./us-format.ts";

test("dollars with US grouping, never rupees", () => {
  assert.equal(usd(1234.5), "$1,234.50");
  assert.equal(usd(-1500000, 0), "-$1,500,000");
  assert.equal(usd(null), "-");
  assert.equal(usd("abc"), "-");
});

test("the session clock is said in New York and IST", () => {
  // Tue 2 Jun 2026, 08:00 New York (EDT, UTC-4): opens in 1h 30m, 19:00 IST.
  const before = usSession(new Date("2026-06-02T12:00:00Z"));
  assert.equal(before.open, false);
  assert.equal(before.text, "US market opens in 1h 30m (09:30 New York, 19:00 IST)");
  // 15:00 New York: open, closes in 1h.
  const open = usSession(new Date("2026-06-02T19:00:00Z"));
  assert.deepEqual(open, { open: true, text: "US market open: closes in 1h 0m (16:00 New York)" });
  // Saturday: the next open is Monday 09:30 New York.
  const weekend = usSession(new Date("2026-06-06T14:00:00Z"));
  assert.equal(weekend.open, false);
  assert.match(weekend.text, /opens in 47h 30m \(09:30 New York, 19:00 IST\)/);
  // A holiday is skipped: Fri 3 Jul 2026 (Independence Day observed).
  const holiday = usSession(new Date("2026-07-03T14:00:00Z"), ["2026-07-03"]);
  assert.match(holiday.text, /opens in 71h 30m/);
  // In winter (EST, UTC-5) 09:30 New York is 20:00 IST.
  assert.match(usSession(new Date("2026-12-28T12:00:00Z")).text, /20:00 IST/);
});

test("quality tones", () => {
  assert.equal(qualityTone("pass"), "good");
  assert.equal(qualityTone("warn"), "warn");
  assert.equal(qualityTone("fail"), "bad");
  assert.equal(qualityTone(undefined), "neutral");
});
