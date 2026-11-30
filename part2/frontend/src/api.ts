import type { AskResponse, Dashboard, EvidenceResponse, Filters, QueryId, Scope } from "./types";

function query(filters: Filters | Scope): string {
  const params = new URLSearchParams();
  if (filters.start) params.set("start", filters.start);
  if (filters.end) params.set("end", filters.end);
  if (filters.city) params.set("city", filters.city);
  filters.stores?.forEach((store) => params.append("stores", store));
  filters.keywords?.forEach((keyword) => params.append("keywords", keyword));
  if (filters.depth) params.set("depth", filters.depth);
  return params.toString();
}

async function request<T>(input: RequestInfo, init?: RequestInit): Promise<T> {
  const response = await fetch(input, init);
  const body = (await response.json()) as T & { error?: { message?: string } };
  if (!response.ok) throw new Error(body.error?.message ?? `Request failed (${response.status})`);
  return body;
}

export function getDashboard(filters: Filters, signal?: AbortSignal): Promise<Dashboard> {
  const suffix = query(filters);
  return request<Dashboard>(`/api/dashboard${suffix ? `?${suffix}` : ""}`, { signal });
}

export function getEvidence(
  filters: Filters | Scope,
  queryId: QueryId,
  offset = 0,
  signal?: AbortSignal,
): Promise<EvidenceResponse> {
  const suffix = query({ ...filters });
  const params = new URLSearchParams(suffix);
  params.set("query_id", queryId);
  params.set("limit", "100");
  params.set("offset", String(offset));
  return request<EvidenceResponse>(`/api/evidence?${params.toString()}`, { signal });
}

export function ask(question: string, filters: Filters | Scope): Promise<AskResponse> {
  return request<AskResponse>("/api/ask", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ question, filters }),
  });
}
