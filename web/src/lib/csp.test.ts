import assert from "node:assert/strict";
import { test } from "node:test";

import { contentSecurityPolicy, newNonce } from "./csp.ts";

test("scripts need the request's nonce; nothing inline or evaluated in production", () => {
  const nonce = newNonce();
  const policy = contentSecurityPolicy(nonce);
  assert.match(policy, new RegExp(`script-src 'self' 'nonce-${nonce}' 'strict-dynamic'(;|$)`));
  assert.doesNotMatch(policy, /unsafe-inline|unsafe-eval/);
  for (const kept of ["frame-ancestors 'none'", "base-uri 'self'", "form-action 'self'", "object-src 'none'"]) {
    assert.ok(policy.includes(kept), kept);
  }
  assert.match(contentSecurityPolicy(nonce, true), /'unsafe-eval'/);
});

test("a new nonce every time", () => {
  const seen = new Set(Array.from({ length: 50 }, newNonce));
  assert.equal(seen.size, 50);
  for (const n of seen) assert.match(n, /^[A-Za-z0-9+/]+=*$/);
});
