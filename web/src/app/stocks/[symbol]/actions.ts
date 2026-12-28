"use server";

import { type ApiResult, type Narration, getJson, sendJson } from "@/lib/api";

import type { AgentPanel, Role } from "@/lib/research-agents";

// The LLM's wording of the brief, checked by the backend; the browser never calls the API.
export async function narrateStock(
  symbol: string,
  _previous: ApiResult<Narration> | null,
  form: FormData,
): Promise<ApiResult<Narration>> {
  const question = String(form.get("question") ?? "").trim().slice(0, 300);
  return sendJson<Narration>("POST", `/stocks/${encodeURIComponent(symbol)}/explain/narrate`, {
    question: question || null,
  });
}

export async function researchStock(symbol: string, role: Role | null): Promise<ApiResult<AgentPanel>> {
  const path = "/stocks/" + encodeURIComponent(symbol) + "/research-agents";
  return role === null ? getJson<AgentPanel>(path) : sendJson<AgentPanel>("POST", path, {role});
}
