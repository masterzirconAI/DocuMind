import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { useSessionStore } from "@/stores/session";

/** Modules enabled by the Pilot for the current organisation. Until loaded, everything is considered enabled. */
export function useFeatures() {
  const tenantId = useSessionStore((s) => s.session?.tenant?.id);
  const { data } = useQuery({
    queryKey: ["tenant-features", tenantId], enabled: !!tenantId, staleTime: 60_000,
    queryFn: () => api<{ modules: Record<string, boolean> }>("/tenant/features"),
  });
  return (module?: string) => !module || !data || data.modules[module] !== false;
}
