/** Thin JSON API client for the FastAPI backend. */

/** API origin for split hosting (e.g. static SPA on Cloudflare Pages +
 *  FastAPI elsewhere). Empty = same-origin (default: local dev proxy /
 *  FastAPI serving the built SPA). Set VITE_API_BASE at build time. */
const API_BASE = (import.meta.env.VITE_API_BASE ?? "").replace(/\/+$/, "");

export interface Table {
  columns: string[];
  rows: (string | number | boolean | null)[][];
}

export interface PlotlyFigure {
  data: unknown[];
  layout: Record<string, unknown>;
  config?: Record<string, unknown>;
}

async function handle<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `API error ${res.status}`;
    try {
      const body = await res.json();
      if (body && body.detail) detail = String(body.detail);
    } catch {
      /* keep default */
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export function getJson<T = any>(path: string): Promise<T> {
  return fetch(API_BASE + path).then((res) => handle<T>(res));
}

export function postJson<T = any>(path: string, body: unknown): Promise<T> {
  return fetch(API_BASE + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }).then((res) => handle<T>(res));
}