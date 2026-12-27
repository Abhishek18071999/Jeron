import assert from "node:assert/strict";
import { test } from "node:test";
import { delivery, validGoal, type Commitment } from "./commitments.ts";

const goal: Commitment = { source:"Quarterly call", announced:"2025-01-15", quarter:"2025-03-31",
  consolidated:true, metric:"revenue", minimum:100 };
const row = { period_end:goal.quarter, filed:"2025-05-15", consolidated:true,
  revenue:1e9, net_profit:null, eps:null };
test("management target compares the correct reporting basis in crores", () => {
  assert.equal(delivery(goal,[row])?.met,true);
  assert.equal(delivery({...goal,minimum:101},[row])?.met,false);
  assert.equal(delivery({...goal,metric:"net_profit"},[row]),null);
  assert.equal(delivery(goal,[{...row,consolidated:false}]),null);
  assert.equal(delivery(goal,[{...row,period_end:"2024-03-31"}]),null);
});
test("reject retrospective targets and invalid dates", () => {
  assert.equal(validGoal({...goal,announced:"2025-04-01"}),false);
  assert.equal(validGoal({...goal,announced:"2025-02-30"}),false);
  assert.equal(validGoal({...goal,quarter:"2025-02-28"}),false);
});
