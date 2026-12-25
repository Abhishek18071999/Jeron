// The Content Security Policy of every page (docs/plans/hardening-v1.md). Scripts run
// only when they carry this request's nonce, or are loaded by one that does
// ('strict-dynamic'): Next.js puts the nonce on its own scripts, read from the policy
// that src/proxy.ts sets on the request. So a script injected into a page (a stored
// note rendered unescaped, say) does not run. Styles are not limited: React's style
// attributes and the chart library need inline styles.
export function contentSecurityPolicy(nonce: string, dev = false): string {
  return [
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "object-src 'none'",
    // Development's fast refresh evaluates code; production never does.
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${dev ? " 'unsafe-eval'" : ""}`,
  ].join("; ");
}

// 122 random bits, base64: new for every request.
export function newNonce(): string {
  return btoa(crypto.randomUUID());
}
