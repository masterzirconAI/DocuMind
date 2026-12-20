import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { Building2, Eye, Search, ShieldCheck } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { startSupervision } from "@/lib/supervision";
import { t } from "@/i18n";
import type { TenantDetail } from "@/types/api";
import { formatDate } from "@/utils/format";
import { Badge, Button, Card, Input, PageHeader } from "@/components/ui/primitives";

const STATUS: Record<string, { label: string; tone: "green" | "red" | "neutral" }> = {
  active: { label: "Actif", tone: "green" }, suspended: { label: "Suspendu", tone: "red" },
  provisioning: { label: "En création", tone: "neutral" }, archived: { label: "Archivé", tone: "neutral" },
};

/** Pilot · Gestion des tenants — pick an organisation and see everything its administrator sees (read-only). */
export default function PilotTenantAdminPage() {
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState("");
  const [opening, setOpening] = useState<string | null>(null);
  const { data: tenants = [], isLoading } = useQuery({ queryKey: ["platform-tenants"], queryFn: () => api<TenantDetail[]>("/platform/tenants") });
  useEffect(() => {
    if (params.get("expired")) { toast.info(t("Vue administrateur terminée")); setParams({}, { replace: true }); }
  }, [params, setParams]);
  const list = useMemo(() => tenants.filter((x) => `${x.name} ${x.slug}`.toLowerCase().includes(q.trim().toLowerCase())), [tenants, q]);

  const open = async (id: string) => {
    setOpening(id);
    try { await startSupervision(id); } catch (e) { toast.error((e as Error).message); setOpening(null); }
  };

  return (
    <div className="space-y-5">
      <PageHeader title={t("Gestion des tenants")}
                  description={t("Choisissez une organisation pour voir tout ce que son administrateur voit : documents, utilisateurs, rôles, workflows, réglages, journaux. Vue en lecture seule, limitée à 60 minutes et inscrite au journal d'audit de l'organisation.")} />
      <div className="relative max-w-md">
        <Search className="pointer-events-none absolute left-3 top-2.5 size-4 text-muted-foreground" />
        <Input className="pl-9" placeholder={t("Rechercher une organisation…")} value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      {isLoading ? <p className="text-sm text-muted-foreground">{t("Chargement…")}</p> : (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {list.map((x) => {
            const st = STATUS[x.status] ?? STATUS.provisioning;
            return (
              <Card key={x.id} className="flex flex-col gap-3 p-4" data-testid={`tenant-${x.slug}`}>
                <div className="flex items-start gap-3">
                  <div className="flex size-10 items-center justify-center rounded-lg bg-accent text-accent-foreground"><Building2 className="size-5" /></div>
                  <div className="min-w-0 flex-1">
                    <div className="truncate font-medium">{x.name}</div>
                    <div className="truncate text-xs text-muted-foreground">{x.slug} · {x.plan?.name ?? t("Sans pack")} · {t("créé le")} {formatDate(x.created_at)}</div>
                  </div>
                  <Badge tone={st.tone}>{t(st.label)}</Badge>
                </div>
                <Button variant="outline" loading={opening === x.id} disabled={x.status === "provisioning"} onClick={() => open(x.id)}>
                  <Eye /> {t("Ouvrir la vue administrateur")}
                </Button>
              </Card>
            );
          })}
          {!list.length && <p className="text-sm text-muted-foreground">{t("Aucune organisation.")}</p>}
        </div>
      )}
      <p className="flex items-center gap-2 text-xs text-muted-foreground"><ShieldCheck className="size-4" />
        {t("Les modifications restent faites depuis « Tenants & plans » (licences, modules, accès des utilisateurs).")}</p>
    </div>
  );
}
