import { create } from "zustand";
import type { Session } from "./types";

interface State {
  session: Session | null;
  /** The phone's owner has been recognised (Face ID, fingerprint or code) since the app was opened. */
  unlocked: boolean;
  serviceId: string | null;
  setSession: (s: Session | null) => void;
  setUnlocked: (v: boolean) => void;
  setService: (id: string | null) => void;
}

export const useSession = create<State>((set) => ({
  session: null,
  unlocked: false,
  serviceId: null,
  setSession: (session) => set((s) => ({ session, serviceId: session?.tenant?.id === s.session?.tenant?.id ? s.serviceId : null })),
  setUnlocked: (unlocked) => set({ unlocked }),
  setService: (serviceId) => set({ serviceId }),
}));

export const useCan = () => {
  const perms = useSession((s) => s.session?.permissions);
  return (p: string) => !!perms?.includes(p);
};
