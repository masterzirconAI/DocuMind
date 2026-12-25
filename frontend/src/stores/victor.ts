import { create } from "zustand";

/** What Victor was launched on: the module, and the selected item(s) if any. Sent with every question. */
export interface VictorContext {
  module?: string;
  path?: string;
  label?: string;
  entity_type?: string;
  entity_id?: string;
  entity_ids?: string[];
  suggestions?: string[];
}

interface VictorState {
  open: boolean;
  context: VictorContext | null;
  prompt: string | null;
  nonce: number;
  launch: (opts?: { context?: VictorContext | null; prompt?: string; autoSend?: boolean }) => void;
  setOpen: (open: boolean) => void;
  clearContext: () => void;
  autoSend: boolean;
}

export const useVictorStore = create<VictorState>((set) => ({
  open: false,
  context: null,
  prompt: null,
  nonce: 0,
  autoSend: false,
  launch: (opts) => set((s) => ({ open: true, context: opts?.context ?? null, prompt: opts?.prompt ?? null,
                                  autoSend: !!opts?.autoSend, nonce: s.nonce + 1 })),
  setOpen: (open) => set({ open }),
  clearContext: () => set({ context: null }),
}));
