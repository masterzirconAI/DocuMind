import { api, refreshSession } from "@/api/client";
import { useServiceStore } from "@/stores/service";
import { useSessionStore } from "@/stores/session";
import type { Session } from "@/types/api";

/** Pilot → read-only view of a tenant as its administrator sees it. The Pilot's own session stays in its
 *  httpOnly refresh cookie: leaving (or the 60-minute expiry, or a reload) simply restores it. */
export async function startSupervision(tenantId: string): Promise<void> {
  const sv = await api<Session>(`/platform/tenants/${tenantId}/supervise`, { method: "POST" });
  useServiceStore.getState().select(null);
  useSessionStore.getState().setSession(sv);
  window.history.pushState(null, "", "/");
  window.dispatchEvent(new PopStateEvent("popstate"));
}

let leaving = false;

export async function exitSupervision(reason?: "expired"): Promise<void> {
  if (leaving) return;
  leaving = true;
  const current = useSessionStore.getState().session?.supervision;
  useServiceStore.getState().select(null);
  try {
    const pilot = await refreshSession(); // back to the Pilot's own session
    if (pilot && current) {
      await api(`/platform/supervision/${current.session_id}/end`, { method: "POST" }).catch(() => undefined);
    }
  } finally {
    leaving = false;
    window.location.assign(`/platform/tenant-admin${reason === "expired" ? "?expired=1" : ""}`);
  }
}
