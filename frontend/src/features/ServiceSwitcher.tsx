import { useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, Check, ChevronDown, Globe2 } from "lucide-react";
import { api } from "@/api/client";
import { DropdownContent, DropdownItem, DropdownLabel, DropdownMenu, DropdownSeparator, DropdownTrigger } from "@/components/ui/overlay";
import { useServiceStore } from "@/stores/service";
import { useSessionStore } from "@/stores/session";
import { cn } from "@/utils/format";
import { t } from "@/i18n";

export interface MyService { id: string; code: string; name: string; description: string | null }

/** Topbar selector of the active service. Hidden for users assigned to no service. */
export function ServiceSwitcher() {
  const qc = useQueryClient();
  const tenantId = useSessionStore((s) => s.session?.tenant?.id ?? null);
  const { serviceId, bind, select } = useServiceStore();
  useEffect(() => { bind(tenantId); }, [tenantId, bind]);
  const q = useQuery({
    queryKey: ["services", "mine", tenantId],
    queryFn: () => api<MyService[]>("/services/mine"),
    enabled: !!tenantId,
    staleTime: 60_000,
  });
  const services = q.data ?? [];
  const current = services.find((s) => s.id === serviceId) ?? null;
  // A remembered service that no longer applies (unassigned, deactivated) falls back to the global view.
  useEffect(() => { if (q.isSuccess && serviceId && !current) select(null); }, [q.isSuccess, serviceId, current, select]);
  if (!tenantId || services.length === 0) return null;

  const change = (id: string | null) => {
    if (id === serviceId) return;
    select(id);
    qc.removeQueries({ predicate: (query) => query.queryKey[0] !== "services" });
    qc.invalidateQueries();
  };
  return (
    <DropdownMenu>
      <DropdownTrigger asChild>
        <button className={cn("flex max-w-[11rem] items-center gap-1.5 rounded-md border px-2 py-1.5 text-xs font-medium hover:bg-muted sm:max-w-[14rem]",
                              current ? "border-primary/40 bg-primary/5 text-primary" : "text-muted-foreground")}
                aria-label={t("Service actif")} data-testid="service-switcher">
          {current ? <Building2 className="size-3.5 shrink-0" /> : <Globe2 className="size-3.5 shrink-0" />}
          <span className="hidden truncate sm:inline">{current ? current.name : t("Tous les services")}</span>
          <ChevronDown className="size-3 shrink-0" />
        </button>
      </DropdownTrigger>
      <DropdownContent align="end" className="w-60">
      <DropdownLabel>{t("Service de travail")}</DropdownLabel>
      <DropdownItem onSelect={() => change(null)}>
        <Globe2 /> <span className="flex-1">{t("Espace commun")}</span>{!current && <Check className="size-3.5" />}
      </DropdownItem>
      <DropdownSeparator />
      {services.map((s) => (
        <DropdownItem key={s.id} onSelect={() => change(s.id)}>
          <Building2 /> <span className="flex-1 truncate">{s.name}</span>{current?.id === s.id && <Check className="size-3.5" />}
        </DropdownItem>
      ))}
      </DropdownContent>
    </DropdownMenu>
  );
}

export function useMyServices() {
  const tenantId = useSessionStore((s) => s.session?.tenant?.id ?? null);
  return useQuery({ queryKey: ["services", "mine", tenantId], queryFn: () => api<MyService[]>("/services/mine"), enabled: !!tenantId, staleTime: 60_000 });
}

/** Reminds where new documents and folders go while a service is selected. */
export function ActiveServiceNotice() {
  const serviceId = useServiceStore((s) => s.serviceId);
  const { data = [] } = useMyServices();
  const current = data.find((s) => s.id === serviceId);
  if (!current) return null;
  return (
    <p className="flex items-center gap-2 rounded-md border border-primary/30 bg-primary/5 px-3 py-2 text-xs text-primary" data-testid="active-service-notice">
      <Building2 className="size-3.5 shrink-0" />
      <span>{t("Vous travaillez dans le service")} <strong>{current.name}</strong> : vous voyez l'espace commun et ce service ; les nouveaux documents et dossiers lui sont rattachés.</span>
    </p>
  );
}

export function ServiceBadge({ serviceId }: { serviceId: string | null | undefined }) {
  const { data = [] } = useMyServices();
  if (!serviceId) return null;
  const s = data.find((x) => x.id === serviceId);
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-primary/30 bg-primary/5 px-2 py-0.5 text-[11px] font-medium text-primary">
      <Building2 className="size-3" />{s?.name ?? t("Service")}
    </span>
  );
}
