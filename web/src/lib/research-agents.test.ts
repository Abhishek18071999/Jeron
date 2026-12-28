import assert from "node:assert/strict";
import test from "node:test";
import { nextAgent, type Role } from "./research-agents.ts";

test("batch skips unavailable, cached, failed or previously attempted roles", () => {
  const panel = {writer:{ready:true},reports:[
    {role:"financial",facts:[],message:"Missing"},
    {role:"market",facts:[{}],result:{status:"ok"}},
    {role:"events",facts:[{}],result:{status:"failed"}},
    {role:"ownership",facts:[{}]},
    {role:"review",facts:[{}]},
  ]} satisfies {writer:{ready:boolean}; reports:{role:Role;facts:unknown[];result?:object;message?:string}[]};
  assert.equal(nextAgent(panel,new Set()),"ownership");
  assert.equal(nextAgent(panel,new Set(["ownership"])),"review");
  assert.equal(nextAgent(panel,new Set(["ownership","review"])),null);
  assert.equal(nextAgent({...panel, writer:{ready:false}},new Set()),null);
});
