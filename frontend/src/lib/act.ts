import { toast } from "sonner";
import type { QueryClient } from "@tanstack/react-query";

/** Run a mutation with a toast and invalidate the given query keys. Returns the result or undefined on error. */
export async function act<T>(fn: () => Promise<T>, opts: { ok?: string; qc?: QueryClient; keys?: unknown[][] } = {}): Promise<T | undefined> {
  try {
    const r = await fn();
    if (opts.ok) toast.success(opts.ok);
    opts.keys?.forEach((k) => opts.qc?.invalidateQueries({ queryKey: k }));
    return r;
  } catch (e) {
    toast.error((e as Error).message);
    return undefined;
  }
}

export const euros = (cents: number | null | undefined, currency = "EUR") =>
  cents == null ? "—" : new Intl.NumberFormat("fr-FR", { style: "currency", currency }).format(cents / 100);
