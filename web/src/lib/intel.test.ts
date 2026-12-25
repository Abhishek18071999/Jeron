import assert from "node:assert/strict";
import { test } from "node:test";

import { byDay, crore, daysOf, filterHref, scopeOf, verdictAgrees, verdictText } from "./intel.ts";

test("crore and lakh", () => {
  assert.equal(crore(110000000), "₹11 cr");
  assert.equal(crore(-16000000, true), "-₹1.6 cr");
  assert.equal(crore(9000000, true), "+₹90 lakh");
  assert.equal(crore(null), "-");
});

test("filters: unknown values fall back, defaults stay out of links", () => {
  assert.equal(scopeOf("mine"), "mine");
  assert.equal(scopeOf("everything"), "nifty500");
  assert.equal(daysOf("90", [7, 30, 90], 30), 90);
  assert.equal(daysOf("45", [7, 30, 90], 30), 30);
  const defaults = { days: 30, scope: "nifty500" };
  assert.equal(filterHref("/stocks/money", { days: 30, scope: "nifty500" }, defaults), "/stocks/money");
  assert.equal(filterHref("/stocks/money", { days: 7, scope: "mine" }, defaults), "/stocks/money?days=7&scope=mine");
});

test("the market's verdict on a label", () => {
  assert.equal(verdictText(9), "stock +9.0% against the Nifty 500 around it");
  assert.equal(verdictText(null), "market's move not known yet");
  assert.equal(verdictAgrees(2, 9), true);
  assert.equal(verdictAgrees(2, -3), false);
  assert.equal(verdictAgrees(-1, 0.4), null); // too small a move to say
});

test("calendar rows by day", () => {
  const rows = [{ day: "2026-12-03", s: "A" }, { day: "2026-12-03", s: "B" }, { day: "2026-12-04", s: "C" }];
  assert.deepEqual(
    byDay(rows).map(([d, r]) => [d, r.map((x) => x.s)]),
    [["2026-12-03", ["A", "B"]], ["2026-12-04", ["C"]]],
  );
});
