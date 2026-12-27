import assert from "node:assert/strict";
import { test } from "node:test";
import { participation, stress } from "./scenarios.ts";

const marks = [
  { ticker: "A", sector: "Banks", value: "400" },
  { ticker: "A", sector: "Banks", value: "100" },
  { ticker: "B", sector: null, value: "500" },
];

test("independent declines aggregate journal entries by ticker", () => {
  const r = stress(marks, "Banks", 20, 5);
  assert.equal(r.loss, 125);
  assert.equal(r.pct, 12.5);
  assert.deepEqual(r.ranked, [["A", 100], ["B", 25]]);
  assert.equal(stress(marks, "Unclassified", 100, 0).loss, 500);
  assert.equal(stress(marks, "Banks", 0, 0).pct, 0);
  assert.throws(() => stress(marks, "Banks", 101, 0), RangeError);
});

test("unpriced holdings are disclosed and never reduce the percentage loss", () => {
  const bad = [null, "NaN", "", "-1"].map((value, i) => ({ ticker: String(i), sector: null, value }));
  assert.equal(stress(bad, "Banks", 20, 5).pct, null);
  const r = stress([...marks, ...bad], "Banks", 20, 5);
  assert.equal(r.pct, 12.5);
  assert.deepEqual(r.missing, ["0", "1", "2", "3"]);
});

test("industry breadth excludes thin and missing samples, ties are neutral", () => {
  const rows = [51, 50, null].map(pct_above_ema200 => ({ stocks: 5, pct_above_ema200 }));
  const r = participation([...rows, { stocks: 2, pct_above_ema200: 100 }], 45, 2);
  assert.equal(r.covered, 2);
  assert.equal(r.strong, 1);
  assert.match(r.message, /majority of stocks at or below/);
  assert.match(participation([], 55, -2).message, /majority of stocks above/);
  assert.match(participation([], 50, 2).message, /midpoint/);
  assert.match(participation([], 55, null).message, /unavailable/);
  assert.match(participation([], null, 2).message, /unavailable/);
});
