import type { FundQuarter } from "./api.ts";

export type Commitment = {
  source: string;
  announced: string;
  quarter: string;
  consolidated: boolean;
  metric: "revenue" | "net_profit";
  minimum: number;
};

export function validGoal(goal: Commitment) {
  const realDate = (d: string) => /^\d{4}-\d\d-\d\d$/.test(d) &&
    Number.isFinite(Date.parse(d)) && new Date(d).toISOString().slice(0,10) === d;
  return !!goal && typeof goal.source === "string" && goal.source.trim().length > 0 &&
    realDate(goal.announced) && realDate(goal.quarter) &&
    /-(03-31|06-30|09-30|12-31)$/.test(goal.quarter) &&
    goal.announced <= goal.quarter && typeof goal.consolidated === "boolean" &&
    ["revenue","net_profit"].includes(goal.metric) && Number.isFinite(goal.minimum);
}

export function delivery(goal: Commitment, quarters: FundQuarter[]) {
  const q = quarters.find(r => r.period_end === goal.quarter && r.consolidated === goal.consolidated);
  if (!validGoal(goal) || !q || q.filed <= goal.announced) return null;
  const value = q[goal.metric];
  if (value === null || !Number.isFinite(value)) return null;
  const actual = value / 1e7;
  return { actual, filed: q.filed, met: actual >= goal.minimum };
}
