import type { Lint } from "./types";

export async function api<T = any>(path: string, opts?: RequestInit): Promise<T> {
  const r = await fetch(path, opts);
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error((body as any).detail || `${r.status}`);
  return body as T;
}

export const post = <T = any>(path: string, body: unknown) =>
  api<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const lint = (caption: unknown, arm: string) => post<Lint>("/api/lint", { caption, arm }).catch(() => null);

export const pretty = (x: unknown): string => {
  if (typeof x === "string") {
    try { return JSON.stringify(JSON.parse(x), null, 2); } catch { return x; }
  }
  return JSON.stringify(x, null, 2);
};

export const pct = (p: number | null | undefined) => (p == null ? "–" : Math.round(p * 100) + "%");
export const fmtS = (s: number | null | undefined) =>
  s == null ? "–" : s < 90 ? s.toFixed(0) + " s" : (s / 60).toFixed(1) + " min";
