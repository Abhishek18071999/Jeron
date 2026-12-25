import { readFileSync } from "node:fs";

// The API tokens, server side only. From the environment (.env) first; else from the
// file the backend makes on its first start (JERON_API_TOKEN_FILE,
// JERON_US_API_TOKEN_FILE), in a Docker volume shared with this app only
// (backend/app/api/security.py). Client components import lib/api.ts for its types
// alone, so this module never reaches the browser.
const known = new Map<string, string>();

export function tokenFrom(envName: string, fileEnvName: string): string {
  const direct = process.env[envName]?.trim();
  if (direct) return direct;
  const path = process.env[fileEnvName]?.trim();
  if (!path) return "";
  const cached = known.get(path);
  if (cached) return cached;
  try {
    const token = readFileSync(path, "utf8").trim();
    if (token) known.set(path, token);
    return token;
  } catch {
    return ""; // not made yet: that backend hasn't started (the US one is optional)
  }
}
