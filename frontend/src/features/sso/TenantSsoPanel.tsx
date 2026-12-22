import { useQuery } from "@tanstack/react-query";
import { Info } from "lucide-react";
import { api } from "@/api/client";
import { ProviderCard, type Cfg } from "@/pages/PilotSsoPage";

/** The organisation's own Google / Microsoft sign-in. mode="tenant": its administrator; mode="pilot": the platform. */
export function TenantSsoPanel({ mode, tenantId, canManage }: { mode: "tenant" | "pilot"; tenantId?: string; canManage: boolean }) {
  const base = mode === "pilot" ? `/platform/tenants/${tenantId}/sso` : "/tenant/sso";
  const queryKey = ["tenant-sso", mode, tenantId ?? "me"];
  const { data = [] } = useQuery({ queryKey, queryFn: () => api<Cfg[]>(base) });
  return (
    <div className="space-y-4" data-testid="tenant-sso">
      <div className="flex items-start gap-3 rounded-xl border bg-gradient-to-br from-sky-50 to-indigo-50/60 p-4 text-sm dark:from-sky-950/30 dark:to-indigo-950/20">
        <Info className="mt-0.5 size-4 shrink-0 text-sky-600" />
        <p className="text-muted-foreground">
          Branchez l'application Google Workspace ou Microsoft Entra de l'organisation. Elle sert aux personnes dont l'adresse appartient à un
          <span className="font-medium text-foreground"> domaine vérifié</span> (onglet « Domaines »). Sans configuration ici, la connexion Google / Microsoft de la plateforme reste utilisée.
        </p>
      </div>
      <div className="grid gap-5 xl:grid-cols-2">
        {data.map((c) => <ProviderCard key={c.provider} cfg={c} canAdmin={canManage} base={base} queryKey={queryKey} organisation />)}
      </div>
    </div>
  );
}
