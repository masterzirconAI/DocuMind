import Constants from "expo-constants";
import { read, write } from "./storage";
import { useSession } from "./session";
import { t } from "./i18n";
import type { Session } from "./types";

const extra = Constants.expoConfig?.extra as { apiUrl: string; uploadUrl: string };
export const API_URL = extra.apiUrl;
export const UPLOAD_URL = extra.uploadUrl;

const REFRESH = "doctasens.refresh";
const DEVICE = "doctasens.device"; // "<id>:<secret>", kept after a sign-out: this phone stays trusted
const TIMEOUT_MS = 20_000;

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) { super(message); }
}

type Options = { method?: string; body?: unknown; query?: Record<string, string | number | boolean | undefined>; timeout?: number };

function url(path: string, query?: Options["query"], base = API_URL): string {
  const pairs = Object.entries(query ?? {}).filter(([, v]) => v !== undefined && v !== "");
  return base + path + (pairs.length ? `?${pairs.map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join("&")}` : "");
}

/** Messages the server sends in English, said in the person's language when they can act on them. */
function explain(code: string, status: number, message?: string): string {
  const known: Record<string, string> = {
    invalid_credentials: t("E-mail ou mot de passe incorrect."),
    account_locked: t("Compte bloqué quelques minutes après trop d'essais."),
    rate_limited: t("Trop d'essais. Patientez une minute."),
    demo_expired: t("Votre démo gratuite est terminée."),
    no_tenant: t("Votre compte n'est rattaché à aucune organisation active."),
    sso_required: t("Votre organisation demande de se connecter avec Google ou Microsoft."),
    too_many_devices: t("Trop de téléphones sur ce compte : retirez-en un d'abord."),
    permission_denied: t("Vous n'avez pas l'autorisation nécessaire."),
    module_disabled: t("Cette fonction n'est pas incluse dans votre organisation."),
    ai_not_configured: t("L'intelligence artificielle n'est pas configurée dans votre organisation."),
    approval_closed: t("Cette demande n'est plus en attente."),
    invalid_password: t("Le mot de passe actuel est incorrect."),
    weak_password: t("10 caractères minimum, avec majuscule, minuscule et chiffre."),
    quarantined: t("Fichier mis en quarantaine par l'antivirus."),
  };
  if (known[code]) return known[code];
  if ([502, 503, 504].includes(status)) return t("Le serveur ne répond pas pour le moment.");
  return message ?? `${t("Erreur")} ${status}`;
}

async function send(target: string, init: RequestInit, timeout = TIMEOUT_MS): Promise<Response> {
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), timeout);
  try {
    // omit: the app never uses the website's cookies
    return await fetch(target, { ...init, credentials: "omit", signal: abort.signal });
  } catch {
    throw new ApiError(0, "network", t("Connexion impossible. Vérifiez votre réseau."));
  } finally {
    clearTimeout(timer);
  }
}

async function parse<T>(res: Response): Promise<T> {
  const text = await res.text();
  let json: any = null;
  try { json = text ? JSON.parse(text) : null; } catch { /* not JSON */ }
  if (!res.ok) {
    const code = json?.error?.code ?? "http_error";
    throw new ApiError(res.status, code, explain(code, res.status, json?.error?.message));
  }
  return json as T;
}

function headers(): Record<string, string> {
  const { session, serviceId } = useSession.getState();
  return {
    ...(session ? { Authorization: `Bearer ${session.access_token}` } : {}),
    ...(session && serviceId ? { "X-Service-ID": serviceId } : {}),
  };
}

async function authorised(run: (h: Record<string, string>) => Promise<Response>): Promise<Response> {
  const res = await run(headers());
  if (res.status !== 401 || !useSession.getState().session) return res;
  return (await renew()) ? run(headers()) : res;
}

export async function api<T>(path: string, opts: Options = {}): Promise<T> {
  return parse<T>(await authorised((h) => send(url(path, opts.query), {
    method: opts.method ?? "GET",
    headers: { ...h, ...(opts.body !== undefined ? { "Content-Type": "application/json" } : {}) },
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  }, opts.timeout)));
}

/** Before sign-in: no session is attached, nothing is renewed. */
export async function anonymous<T>(path: string, body?: unknown): Promise<T> {
  return parse<T>(await send(url(path), body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  }));
}

export async function upload<T>(path: string, form: FormData): Promise<T> {
  return parse<T>(await authorised((h) => send(url(path, undefined, UPLOAD_URL), { method: "POST", headers: h, body: form }, 180_000)));
}

/** An address and the headers to open it with, for the system's own downloader. */
export async function fileRequest(path: string, query?: Options["query"]) {
  await renew(); // the downloader cannot retry by itself: start with a fresh token
  return { url: url(path, query), headers: headers() };
}

// ------------------------------------------------------------------ session
export async function keep(session: Session): Promise<void> {
  await write(REFRESH, session.refresh_token);
  if (session.device_secret) await write(DEVICE, `${session.device_id}:${session.device_secret}`);
  useSession.getState().setSession(session);
}

export async function knownDevice(): Promise<{ id?: string; secret?: string }> {
  const [id, secret] = (await read(DEVICE))?.split(":") ?? [];
  return id && secret ? { id, secret } : {};
}

/** The server answered that the session is over (as opposed to: no network). */
const over = (e: unknown) => e instanceof ApiError && [401, 403].includes(e.status);

let renewing: Promise<boolean> | null = null;

/** Fresh access token (optionally in another organisation). False when the person must sign in again. */
export function renew(tenantId?: string): Promise<boolean> {
  if (renewing && !tenantId) return renewing;
  const run = (async () => {
    const token = await read(REFRESH);
    if (!token) return false;
    try {
      await keep(await anonymous<Session>("/auth/mobile/refresh", { refresh_token: token, tenant_id: tenantId ?? null }));
      return true;
    } catch (e) {
      if (tenantId || !over(e)) throw e;
      await clearSession();
      return false;
    }
  })();
  if (!tenantId) renewing = run.finally(() => { renewing = null; });
  return tenantId ? run : renewing!;
}

export const hasSession = async () => !!(await read(REFRESH));

export async function clearSession(): Promise<void> {
  await write(REFRESH, null);
  useSession.getState().setSession(null);
}

export async function signOut(): Promise<void> {
  try { await api("/auth/logout", { method: "POST" }); } catch { /* offline: forgotten here all the same */ }
  await clearSession();
}

export async function forgetThisPhone(): Promise<void> {
  const { id } = await knownDevice();
  await api(`/auth/devices/${id ?? useSession.getState().session?.device_id}`, { method: "DELETE" });
  await write(DEVICE, null);
  await clearSession();
}
