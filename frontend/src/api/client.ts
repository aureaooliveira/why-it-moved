import type { CandleRange, Candles, MoveDetail, MoveQuery, MoveSummary, Pair } from "./types";

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

type Params = Record<string, string | number | undefined>;

function buildUrl(path: string, params: Params = {}): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined) search.set(key, String(value));
  }
  const query = search.toString();
  return query ? `${path}?${query}` : path;
}

async function request<T>(url: string): Promise<T> {
  const response = await fetch(url);
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      // keep the status text when the body is not JSON
    }
    throw new ApiError(response.status, detail || `HTTP ${response.status}`);
  }
  return (await response.json()) as T;
}

export function getPairs(): Promise<Pair[]> {
  return request<Pair[]>("/api/pairs");
}

export function getCandles(pair: string, range: CandleRange = {}): Promise<Candles> {
  return request<Candles>(buildUrl(`/api/pairs/${encodeURIComponent(pair)}/candles`, { ...range }));
}

export function getMoves(params: MoveQuery = {}): Promise<MoveSummary[]> {
  return request<MoveSummary[]>(buildUrl("/api/moves", { ...params }));
}

export function getMove(id: string): Promise<MoveDetail> {
  return request<MoveDetail>(`/api/moves/${encodeURIComponent(id)}`);
}
