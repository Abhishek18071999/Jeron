import assert from "node:assert/strict";
import { test } from "node:test";
import { growth } from "./quarter-growth.ts";

const rows = ["2026-03-31", "2025-12-31", "2025-03-31", "2024-12-31"].map((period_end, i) => ({
  period_end, revenue: [120, 110, 100, 100][i], net_profit: [-5, 8, 10, -1][i], consolidated: true,
}));

test("growth crosses the calendar year and preserves losses", () => {
  const result = growth(rows)!;
  assert.deepEqual(result[0], { field: "revenue", now: 20, previous: 10, change: 10 });
  assert.deepEqual(result[1], { field: "net_profit", now: -150, previous: null, change: null });
});

test("no substitution across gaps, scope changes or invalid bases", () => {
  assert.equal(growth([]), null);
  assert.equal(growth([{ ...rows[0], period_end: "2026-03-15" }]), null);
  assert.equal(growth([rows[0], ...rows.slice(2)])![0].change, null);
  for (const patch of [{ revenue: 0 }, { revenue: null }, { consolidated: false }]) {
    assert.equal(growth([rows[0], { ...rows[2], ...patch }])![0].now, null);
  }
});
