/**
 * API client. The access token lives in memory only; the refresh token is an
 * httpOnly cookie handled by the browser. A 401 triggers one silent refresh.
 */
import { useServiceStore } from "@/stores/service";
import { useSessionStore } from "@/stores/session";
import type { Session } from "@/types/api";
import { recordError } from "@/stores/errors";
import { t } from "@/i18n";

export const API_BASE = import.meta.env.VITE_API_BASE ?? "/api/v1";
/** Site host → API host for direct uploads (the former name keeps working until its DNS records are removed). */
const DIRECT_UPLOAD_HOSTS: Record<string, string> = {
  "filewitai.zirconai.fr": "https://api.filewitai.zirconai.fr/api/v1",
  "doctasensai.zirconai.fr": "https://api.doctasensai.zirconai.fr/api/v1",
};
/** File uploads go straight to the API host: the web host's proxy (Vercel) caps request bodies at about 4.5 MB. */
export const UPLOAD_BASE: string = import.meta.env.VITE_UPLOAD_BASE
  ?? (typeof window !== "undefined" && DIRECT_UPLOAD_HOSTS[window.location.hostname]) ?? API_BASE;

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details?: unknown,
  ) {
    super(message);
  }
}

let refreshing: Promise<Session | null> | null = null;

export async function refreshSession(): Promise<Session | null> {
  if (!refreshing) {
    const attempt = () => fetch(`${API_BASE}/auth/refresh`, { method: "POST", credentials: "include" });
    refreshing = attempt()
      .then(async (r) => {
        if (r.ok) return (await r.json()) as Session;
        // Another tab (or a request cut by a reload) rotated the token a moment ago: the new cookie is in the jar.
        const code = (await r.json().catch(() => ({})))?.error?.code;
        if (code !== "refresh_superseded") return null;
        await new Promise((res) => setTimeout(res, 400));
        const again = await attempt();
        return again.ok ? ((await again.json()) as Session) : null;
      })
      .catch(() => null)
      .then((s) => {
        useSessionStore.getState().setSession(s);
        return s;
      })
      .finally(() => {
        refreshing = null;
      });
  }
  return refreshing;
}

type Options = Omit<RequestInit, "body"> & { body?: unknown; query?: Record<string, unknown>; raw?: boolean };

function buildUrl(path: string, query?: Record<string, unknown>, base: string = API_BASE) {
  const url = new URL(`${base}${path}`, window.location.origin);
  Object.entries(query ?? {}).forEach(([k, v]) => {
    if (v === undefined || v === null || v === "") return;
    if (Array.isArray(v)) v.forEach((item) => url.searchParams.append(k, String(item)));
    else url.searchParams.set(k, String(v));
  });
  return url.toString();
}

export async function api<T>(path: string, opts: Options = {}, retry = true): Promise<T> {
  const token = useSessionStore.getState().session?.access_token;
  const headers = new Headers(opts.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const serviceId = useServiceStore.getState().serviceId;
  if (serviceId && token) headers.set("X-Service-ID", serviceId);
  let body: BodyInit | undefined;
  if (opts.body instanceof FormData) body = opts.body;
  else if (opts.body !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(opts.body);
  }
  const direct = opts.body instanceof FormData && UPLOAD_BASE !== API_BASE;
  const res = await fetch(buildUrl(path, opts.query, direct ? UPLOAD_BASE : API_BASE),
                          { ...opts, headers, body, credentials: direct ? "omit" : "include" });
  if (res.status === 401 && useSessionStore.getState().session?.supervision) {
    // The supervision view expired or was closed: go back to the Pilot console, never silently elsewhere.
    void import("@/lib/supervision").then((m) => m.exitSupervision("expired"));
    throw new ApiError(401, "supervision_ended", "La vue administrateur est terminée");
  }
  if (res.status === 401 && retry && !path.startsWith("/auth/login")) {
    const s = await refreshSession();
    if (s) return api<T>(path, opts, false);
  }
  if (!res.ok) {
    let payload: { error?: { code: string; message: string; details?: unknown } } = {};
    try {
      payload = await res.json();
    } catch {
      /* non-JSON error */
    }
    if (payload.error?.code === "demo_expired" && !path.startsWith("/auth/")) {
      // The free demo just ended: one clear explanation on the login page rather than errors on every screen.
      useSessionStore.getState().setSession(null);
      window.location.assign("/login?demo=expired");
    }
    if (payload.error?.code === "service_access_denied" && serviceId) {
      // Unassigned or deactivated meanwhile: fall back to the global view instead of failing everywhere.
      useServiceStore.getState().select(null);
      if (retry) return api<T>(path, opts, false);
    }
    recordError(`API ${opts.method ?? "GET"} ${path} → ${res.status} ${payload.error?.code ?? ""} ${payload.error?.message ?? ""}`.trim());
    throw new ApiError(
      res.status,
      payload.error?.code ?? ([502, 503, 504].includes(res.status) ? "service_unavailable" : "http_error"),
      payload.error?.message ?? ([502, 503, 504].includes(res.status)
        ? t("Le serveur Filewit AI ne répond pas pour le moment. Réessayez dans quelques instants.")
        : `${t("Erreur")} ${res.status}`),
      payload.error?.details,
    );
  }
  if (opts.raw) return res as unknown as T;
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** Fetch a protected file as a Blob (used for previews and downloads). */
export async function fetchBlob(path: string, query?: Record<string, unknown>): Promise<Blob> {
  const res = await api<Response>(path, { raw: true, query });
  return res.blob();
}

export async function downloadFile(path: string, filename: string, query?: Record<string, unknown>) {
  const blob = await fetchBlob(path, query);
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** POST and read a server-sent event stream (auth, silent refresh and errors handled like `api`). */
export async function streamEvents(path: string, body: unknown, onEvent: (event: string, data: any) => void, signal?: AbortSignal): Promise<void> {
  const res = await api<Response>(path, { method: "POST", body, raw: true, signal, headers: { Accept: "text/event-stream" } });
  if (!res.body) throw new ApiError(500, "no_stream", "Flux indisponible");
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let cut: number;
    while ((cut = buffer.indexOf("\n\n")) >= 0) {
      const block = buffer.slice(0, cut);
      buffer = buffer.slice(cut + 2);
      let event = "message";
      const data: string[] = [];
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
      }
      if (data.length) onEvent(event, JSON.parse(data.join("\n")));
    }
  }
}
