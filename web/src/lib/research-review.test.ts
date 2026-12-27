import assert from "node:assert/strict";
import { test } from "node:test";
import { allocate, impliedGrowth } from "./allocation.ts";
import { cashReview, ownership, screen } from "./company-review.ts";
import { afterExit, discipline, exits, windows } from "./trade-review.ts";
import type { BacktestTrade, Candle, JournalEntry, StockFundamentals, StockShareholding } from "./api.ts";

test("binding sector caps redistribute to other stocks and preserve residual cash", () => {
  const marks = ["A","B","C","C"].map(ticker => ({ticker,sector:ticker === "C" ? "Y" : "X",value:"250"}));
  const plan = allocate(marks,1000,40,30)!;
  assert.deepEqual(plan.rows.map(s => s.target),[200,200,300]);
  assert.equal(plan.residual,300);
  assert.equal(plan.turnover,300);
  assert.equal(allocate([{...marks[0],value:null}],1000,40,30),null);
  assert.equal(allocate([{...marks[0],sector:null}],1000,40,30),null);
  assert.equal(allocate(marks,0,40,30),null);
});

test("inverse volatility redistributes a capped stock's excess to eligible names", () => {
  const marks = ["A","B","C"].map(ticker => ({ticker,sector:ticker,value:"100"}));
  const result = allocate(marks,300,80,40,{A:10,B:20,C:20})!;
  assert.deepEqual(result.rows.map(r => r.target),[120,90,90]);
  assert.equal(allocate(marks,300,80,40,{A:null,B:20,C:20}),null);
});

test("implied growth compounds and rejects negative earnings", () => {
  assert.ok(Math.abs(impliedGrowth(20,20,10,5)!-10)<1e-8);
  assert.equal(impliedGrowth(40,10,0,2),100);
  assert.equal(impliedGrowth(-20,20,10,5),null);
});

const f: StockFundamentals = {
  symbol:"ABC", as_of:"2026-04-30", version:"test", score:null, quality:0, valuation:0,
  rejected:null, notes:[], quarters:[{period_end:"2026-03-31", filed:"2026-04-20",
    consolidated:true, revenue:200, net_profit:10, eps:1}],
  financial:false, facts:{sales_growth:0.3,eps_growth:0.2}, health:{cash_flow:[
  {year_end:"2025-03-31",profit:100,operating_cash_flow:120},
  {year_end:"2024-03-31",profit:null,operating_cash_flow:500},
],balance_sheet_as_of:null, roe:null, roce:null, debt_equity:null, ev_ebitda:null,
  equity:null,debt:null,cash:null,warnings:[],notes:[]}};
const h = {as_of:"2026-04-30",quarters:["2026-03-31","2025-12-31","2025-09-30"].map((quarter_end,i) =>
  ({quarter_end,regular:true,fii_pct:10-i,dii_pct:5}))} as StockShareholding;
test("cash review only compares matched earnings for nonfinancial issuers", () => {
  assert.equal(cashReview(f)?.conversion,1.2);
  assert.equal(cashReview({...f,financial:true}),null);
  assert.equal(screen(f,h).label,"Matches");
  assert.equal(screen(f,null).label,"Incomplete");
  assert.equal(screen(f,{...h,as_of:"2027-04-30"}).label,"Incomplete");
  assert.equal(screen({...f,rejected:"Debt"},h).label,"Review warnings");
  assert.equal(screen({...f,facts:{}},h).label,"Incomplete");
});
test("ownership ignores capital changes and stops at missing quarter or missing component", () => {
  const [a,b,c] = h.quarters;
  assert.equal(ownership({...h,quarters:[a,{...b,regular:false},b,c]}).streak,2);
  assert.equal(ownership({...h,quarters:[a,c]}).latest,null);
  assert.equal(ownership({...h,quarters:[a,{...b,dii_pct:null},c]}).streak,0);
});
test("post-exit comparison requires exact base and completed horizons", () => {
  const bars = [100,120,90,80,110,130].map((close,i) => ({time:"2026-02-0"+(i+1),close:String(close)})) as Candle[];
  const rows = afterExit(bars.reverse(),"2026-02-01");
  assert.equal(rows.length,1);
  assert.equal(Math.round(rows[0].change),30);
  assert.equal(Math.round(rows[0].low),-20);
  assert.equal(afterExit(bars,"2026-01-31").length,0);
});
test("execution review distinguishes restated fills and unrecorded decisions", () => {
  const row = {followed_plan:null,position:{realised_pnl:"100",r_multiple:null},
    signal:{entry_high:"100",valid_until:"2026-03-31"},
    fills:[{side:"buy",price:"102",shares:10,trade_date:"2026-04-01",charges:"5",charges_estimated:true}]} as JournalEntry;
  const result = discipline([row,{...row,basis_note:"split",followed_plan:false}]);
  assert.equal(result.groups[2].count,1);
  assert.equal(result.matched,1);
  assert.equal(result.late,1);
  assert.equal(result.excess,20);
  assert.equal(result.charges,10);
  assert.deepEqual(result.exceptions[0].notes,["Above entry ceiling","After expiry"]);
  assert.deepEqual(result.exceptions[1].notes,["Marked off plan"]);
});
test("cost sensitivity ignores unfinished trades and debits both legs", () => {
  const row = {segment:"oos",exit_reason:"stop",shares:10,entry_price:"110",exit_price:"90",net_pnl:"-205",r_multiple:"-1"} as BacktestTrade;
  const r = exits([row,{...row,open_at_end:true},{...row,segment:"holdout"}]);
  assert.equal(r.length,2);
  assert.equal(r[0].stressed,-207);
});
test("rolling comparisons skip missing benchmark endpoints", () => {
  const points = [100,110,99].map((equity,i) => ({equity,benchmark:i === 2 ? null : 100,date:String(i),drawdown_pct:0}));
  assert.equal(windows(points),null);
  assert.equal(windows(points,1)?.wins,1);
  assert.equal(windows(points,1)?.count,1);
});
