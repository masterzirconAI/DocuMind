import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "@/api/client";
import { useServiceStore } from "@/stores/service";
import { useSessionStore } from "@/stores/session";

function session() {
  useSessionStore.getState().setSession({ access_token: "tok", expires_in: 900, user: {} as never, tenant: { id: "t1" } as never,
    tenants: [], permissions: [], platform_capabilities: [] });
}

describe("api client", () => {
  afterEach(() => { vi.restoreAllMocks(); useServiceStore.setState({ tenantId: null, serviceId: null }); useSessionStore.getState().setSession(null); });

  it("sends the active service on every authenticated call", async () => {
    session();
    useServiceStore.getState().bind("t1");
    useServiceStore.getState().select("svc-1");
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("[]", { status: 200 }));
    await api("/folders");
    const headers = fetchMock.mock.calls[0][1]!.headers as Headers;
    expect(headers.get("Authorization")).toBe("Bearer tok");
    expect(headers.get("X-Service-ID")).toBe("svc-1");
  });

  it("falls back to the shared space when the service is no longer allowed", async () => {
    session();
    useServiceStore.getState().bind("t1");
    useServiceStore.getState().select("svc-gone");
    const fetchMock = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(JSON.stringify({ error: { code: "service_access_denied", message: "no" } }), { status: 403 }))
      .mockResolvedValueOnce(new Response("[]", { status: 200 }));
    await expect(api("/documents")).resolves.toEqual([]);
    expect(useServiceStore.getState().serviceId).toBeNull();
    expect((fetchMock.mock.calls[1][1]!.headers as Headers).get("X-Service-ID")).toBeNull();
  });

  it("does not send a service header without a session", async () => {
    useServiceStore.setState({ tenantId: "t1", serviceId: "svc-1" });
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("{}", { status: 200 }));
    await api("/health/ready");
    expect((fetchMock.mock.calls[0][1]!.headers as Headers).get("X-Service-ID")).toBeNull();
  });
});

describe("silent refresh", () => {
  afterEach(() => vi.restoreAllMocks());
  it("retries once when another tab already rotated the refresh token", async () => {
    const { refreshSession } = await import("@/api/client");
    const ok = { access_token: "new", expires_in: 900, user: {}, tenant: null, tenants: [], permissions: [], platform_capabilities: [] };
    const fetchMock = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(JSON.stringify({ error: { code: "refresh_superseded" } }), { status: 401 }))
      .mockResolvedValueOnce(new Response(JSON.stringify(ok), { status: 200 }));
    const s = await refreshSession();
    expect(s?.access_token).toBe("new");
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});
