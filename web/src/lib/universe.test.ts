import test from "node:test";
import assert from "node:assert/strict";
import { category, selectRows, type Candidate } from "./universe.ts";

const a:Candidate={symbol:"ABC",sector:"IT",period:"2025-03-31",financial:false,sales:0.3,earnings:0.2,
  margin_change:null,conversion:null,cash_year:null,roe:null,leverage:null,peers:3,median_sales:0.2,reason:null,warnings:[]};

test("warnings and missing data take precedence over growth",()=>{
  assert.equal(category(a),"Growing");
  assert.equal(category({...a,warnings:["Audit"]}),"Warnings");
  assert.equal(category({...a,earnings:null}),"Incomplete");
  assert.equal(category({...a,sales:0}),"Other");
});
test("peer filter requires a known median and strictly higher growth",()=>{
  const rows=[a,{...a,median_sales:null},{...a,median_sales:0.3},{...a,sector:"Retail"}];
  assert.deepEqual(selectRows(rows,"Growing","IT"," ab ",true),[a]);
});
