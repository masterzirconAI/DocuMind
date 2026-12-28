import { beforeEach, expect, it, vi } from "vitest";

const store = new Map<string, string>();
vi.mock("expo-constants", () => ({ default: { expoConfig: { extra: { apiUrl: "https://site.test/api/v1", uploadUrl: "https://api.test/api/v1" } } } }));
vi.mock("expo-localization", () => ({ getLocales: () => [{ languageCode: "fr" }] }));
vi.mock("../src/storage", () => ({
  read: async (k: string) => store.get(k) ?? null,
  write: async (k: string, v: string | null) => { if (v === null) store.delete(k); else store.set(k, v); },
}));

import { api, knownDevice, keep, renew, signOut } from "../src/api";
import { useSession } from "../src/session";
import type { Session } from "../src/types";

const session = (n: number, over: Partial<Session> = {}): Session => ({
  access_token: `access-${n}`, refresh_token: "refresh", device_id: "dev", device_secret: null, tenant: { id: "t1", slug: "a", name: "A" },
  tenants: [], permissions: [], user: { id: "u", email: "a@b.fr", full_name: "A" }, ...over,
});
const reply = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
const fetchMock = vi.fn();
vi.stubGlobal("fetch", fetchMock);

beforeEach(async () => {
  store.clear();
  fetchMock.mockReset();
  await keep(session(1, { device_secret: "s3cret" }));
});

it("renews an expired token once for simultaneous requests, then repeats them", async () => {
  fetchMock.mockImplementation(async (url: string, init: RequestInit) => {
    if (url.endsWith("/auth/mobile/refresh")) return reply(200, session(2));
    const token = (init.headers as Record<string, string>).Authorization;
    return token === "Bearer access-2" ? reply(200, { ok: true }) : reply(401, { error: { code: "token_expired" } });
  });
  expect(await Promise.all([api("/a"), api("/b")])).toEqual([{ ok: true }, { ok: true }]);
  expect(fetchMock.mock.calls.filter(([u]) => String(u).endsWith("/refresh"))).toHaveLength(1);
});

it("keeps the session when the network fails, drops it when the server says it is over", async () => {
  fetchMock.mockRejectedValueOnce(new TypeError("offline"));
  await expect(renew()).rejects.toMatchObject({ code: "network" });
  expect(store.get("doctasens.refresh")).toBe("refresh");
  fetchMock.mockResolvedValueOnce(reply(401, { error: { code: "session_expired" } }));
  expect(await renew()).toBe(false);
  expect(store.has("doctasens.refresh")).toBe(false);
  expect(useSession.getState().session).toBeNull();
});

it("signing out forgets the session but this phone stays trusted", async () => {
  fetchMock.mockRejectedValueOnce(new TypeError("offline"));
  await signOut();
  expect(store.has("doctasens.refresh")).toBe(false);
  expect(await knownDevice()).toEqual({ id: "dev", secret: "s3cret" });
});
