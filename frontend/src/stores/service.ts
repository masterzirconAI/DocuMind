import { create } from "zustand";

/**
 * Active service (département) of the current organisation. Sent on every API call as `X-Service-ID`;
 * none = tenant-global resources only. Remembered per organisation in this browser.
 */
interface ServiceState {
  tenantId: string | null;
  serviceId: string | null;
  bind: (tenantId: string | null) => void;
  select: (serviceId: string | null) => void;
}

const key = (tenantId: string) => `documind-service:${tenantId}`;
const read = (tenantId: string) => {
  try { return localStorage.getItem(key(tenantId)); } catch { return null; }
};

export const useServiceStore = create<ServiceState>((set, get) => ({
  tenantId: null,
  serviceId: null,
  bind: (tenantId) => {
    if (tenantId === get().tenantId) return;
    set({ tenantId, serviceId: tenantId ? read(tenantId) : null });
  },
  select: (serviceId) => {
    const tenantId = get().tenantId;
    if (tenantId) {
      try {
        if (serviceId) localStorage.setItem(key(tenantId), serviceId);
        else localStorage.removeItem(key(tenantId));
      } catch { /* private mode: keep it in memory */ }
    }
    set({ serviceId });
  },
}));
