import test from "node:test";
import assert from "node:assert/strict";
import { benchmark, excerpts, reconcile } from "./local-review.ts";

test("broker lots combine, mismatches retain both sides",()=>{
 const diff=reconcile("symbol,quantity\na,3\nB,5",[{ticker:"A",shares:1},{ticker:"A",shares:2},{ticker:"C",shares:7}]);
 assert.deepEqual(diff.map(r=>r.difference),[5,-7]);
 assert.throws(()=>reconcile("symbol,quantity\na,2\nA,2",[]));
 assert.throws(()=>reconcile("symbol,quantity\na,-2",[]));
});
test("holdout starts from previous close and gaps fail",()=>{
 const prices=[100,120,90].map((equity,i)=>({date:"2025-01-0"+(i+1),equity}));
 const csv="date,close\n2025-01-01,10\n2025-01-02,15\n2025-01-03,15";
 assert.equal(benchmark(csv,prices,"2025-01-03")[1].spread,-25);
 assert.throws(()=>benchmark(csv.replace("2025-01-02","2025-01-04"),prices,"2025-01-03"));
 assert.throws(()=>benchmark(csv+"\n2025-01-01,10",prices,"2025-01-03"));
});
test("source lines retain negations and are bounded",()=>{
 const found=excerpts("Notes\nNo material weakness found.\n"+"guidance\n".repeat(19));
 assert.equal(found[3].items[0].line,2);
 assert.match(found[3].items[0].text,/No material/);
 assert.equal(found[0].count,19);
 assert.equal(found[0].items.length,15);
});
