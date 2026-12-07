// The frontend talks only to the JSON endpoints under /api (PRD 9).
import type { AskResponse, CarDetail, CarList, EditBody, EditResponse, Evaluation, Fix, Health, LotItem, PeerPrices, Summary } from "./types";

export class ApiError extends Error {
  constructor(public status: number, message: string, public fallback = false) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, { headers: { "Content-Type": "application/json", ...(init?.headers || {}) }, ...init });
  } catch {
    throw new ApiError(0, "Cannot reach the LotLens server.");
  }
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    let fallback = false;
    try {
      const body = await res.json();
      detail = body.detail || detail;
      fallback = !!body.fallback;
    } catch { /* not JSON */ }
    throw new ApiError(res.status, detail, fallback);
  }
  return res.json() as Promise<T>;
}

export interface CarFilters { status?: string; step?: number | null; age_band?: string | null; evidence?: string | null; sort?: string; limit?: number }

export const api = {
  health: () => request<Health>("/api/health"),
  summary: () => request<Summary>("/api/summary"),
  cars: (f: CarFilters) => {
    const q = new URLSearchParams();
    if (f.status) q.set("status", f.status);
    if (f.step) q.set("step", String(f.step));
    if (f.age_band) q.set("age_band", f.age_band);
    if (f.evidence) q.set("evidence", f.evidence);
    if (f.sort) q.set("sort", f.sort);
    q.set("limit", String(f.limit ?? 500));
    return request<CarList>(`/api/cars?${q.toString()}`);
  },
  lot: () => request<{ items: LotItem[] }>("/api/lot"),
  car: (id: string) => request<CarDetail>(`/api/cars/${encodeURIComponent(id)}`),
  peerPrices: (id: string) => request<PeerPrices>(`/api/cars/${encodeURIComponent(id)}/peers/prices`),
  edit: (id: string, body: EditBody) => request<EditResponse>(`/api/cars/${encodeURIComponent(id)}/edit`, { method: "POST", body: JSON.stringify(body) }),
  reset: (id: string) => request<{ ok: boolean }>(`/api/cars/${encodeURIComponent(id)}/reset`, { method: "POST" }),
  resetAll: (token: string) => request<{ ok: boolean; cars_reset: number }>("/api/admin/reset", { method: "POST", headers: { "X-Admin-Token": token } }),
  decide: (fixId: string, decision: "approve" | "edit" | "dismiss", text?: string) =>
    request<Fix>(`/api/fixes/${encodeURIComponent(fixId)}/decision`, { method: "POST", body: JSON.stringify({ decision, text }) }),
  ask: (id: string, question: string) => request<AskResponse>(`/api/cars/${encodeURIComponent(id)}/ask`, { method: "POST", body: JSON.stringify({ question }) }),
  evaluation: () => request<Evaluation>("/api/evaluation"),
};
