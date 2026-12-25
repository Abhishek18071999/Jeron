// Every page, server action and route handler needs a login (src/lib/auth.ts), except
// the login page itself and static files. Every response gets the Content Security
// Policy with a new nonce (src/lib/csp.ts); Next.js reads it from the request's header
// and puts the nonce on its scripts.
import { type NextRequest, NextResponse } from "next/server";

import { SESSION_COOKIE, loginConfig, validSession } from "@/lib/auth";
import { contentSecurityPolicy, newNonce } from "@/lib/csp";

const POLICY = "Content-Security-Policy";

export function proxy(request: NextRequest) {
  const policy = contentSecurityPolicy(newNonce(), process.env.NODE_ENV === "development");
  const headers = new Headers(request.headers);
  headers.set(POLICY, policy);
  const withPolicy = (response: NextResponse) => {
    response.headers.set(POLICY, policy);
    return response;
  };
  const pass = () => withPolicy(NextResponse.next({ request: { headers } }));

  const config = loginConfig();
  if (config.mode === "off") return pass();
  const { pathname, search } = request.nextUrl;
  if (pathname === "/login") return pass();
  if (config.mode === "on" && validSession(request.cookies.get(SESSION_COOKIE)?.value, config)) {
    return pass();
  }
  if (pathname.startsWith("/api/")) {
    return withPolicy(NextResponse.json({ error: "Log in first" }, { status: 401 }));
  }
  const url = request.nextUrl.clone();
  url.pathname = "/login";
  url.search = pathname === "/" ? "" : `?next=${encodeURIComponent(pathname + search)}`;
  return withPolicy(NextResponse.redirect(url));
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|icons/|favicon.ico|manifest.webmanifest).*)"],
};
