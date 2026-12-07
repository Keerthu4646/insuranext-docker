import type { Problem, Role, TokenPair } from "./types";

// Access token lives in memory only; the refresh token in sessionStorage (cleared when the tab closes).
let accessToken: string | null = null;
let roles: Role[] = [];
const REFRESH_KEY = "insuranext.refresh";
const listeners = new Set<() => void>();

export class ApiError extends Error {
  constructor(public problem: Problem) {
    super(problem.detail);
  }
}

export const session = {
  get roles() { return roles; },
  get isAuthenticated() { return accessToken !== null; },
  set(t: TokenPair) {
    accessToken = t.access_token;
    roles = t.roles;
    sessionStorage.setItem(REFRESH_KEY, t.refresh_token);
    listeners.forEach((l) => l());
  },
  clear() {
    accessToken = null;
    roles = [];
    sessionStorage.removeItem(REFRESH_KEY);
    listeners.forEach((l) => l());
  },
  subscribe(l: () => void) { listeners.add(l); return () => { listeners.delete(l); }; },
};

async function refresh(): Promise<boolean> {
  const rt = sessionStorage.getItem(REFRESH_KEY);
  if (!rt) return false;
  const r = await fetch("/api/auth/refresh", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refresh_token: rt }) });
  if (!r.ok) { session.clear(); return false; }
  session.set(await r.json());
  return true;
}

export async function signOut(): Promise<void> {
  const rt = sessionStorage.getItem(REFRESH_KEY);
  if (rt) await fetch("/api/auth/logout", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refresh_token: rt }) }).catch(() => undefined);
  session.clear();
}

export async function restoreSession(): Promise<boolean> {
  return accessToken !== null || refresh();
}

export async function api<T>(path: string, init: { method?: string; body?: unknown; headers?: Record<string, string>; text?: boolean } = {}, retry = true): Promise<T> {
  const headers: Record<string, string> = { ...(init.headers ?? {}) };
  if (init.body !== undefined) headers["Content-Type"] = "application/json";
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
  const r = await fetch(`/api${path}`, { method: init.method ?? "GET", headers, body: init.body === undefined ? undefined : JSON.stringify(init.body) });
  if (r.status === 401 && retry && (await refresh())) return api<T>(path, init, false);
  if (!r.ok) {
    let problem: Problem;
    try { problem = await r.json(); } catch { problem = { status: r.status, title: r.statusText, detail: r.statusText, code: "http_error" }; }
    throw new ApiError(problem);
  }
  if (r.status === 204) return undefined as T;
  return (init.text ? r.text() : r.json()) as Promise<T>;
}

export function newIdempotencyKey(): string {
  return crypto.randomUUID().replace(/-/g, "");
}

/** Downloads an authenticated file (e.g. a PDF) and saves it with the server's file name. */
export async function download(path: string, fallbackName: string, retry = true): Promise<void> {
  const headers: Record<string, string> = accessToken ? { Authorization: `Bearer ${accessToken}` } : {};
  const r = await fetch(`/api${path}`, { headers });
  if (r.status === 401 && retry && (await refresh())) return download(path, fallbackName, false);
  if (!r.ok) {
    let problem: Problem;
    try { problem = await r.json(); } catch { problem = { status: r.status, title: r.statusText, detail: r.statusText, code: "http_error" }; }
    throw new ApiError(problem);
  }
  const name = /filename="([^"]+)"/.exec(r.headers.get("Content-Disposition") ?? "")?.[1] ?? fallbackName;
  const url = URL.createObjectURL(await r.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
