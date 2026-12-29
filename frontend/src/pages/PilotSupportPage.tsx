import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { formatDateTime } from "@/utils/format";
import { Card, CardHeader, Input, PageHeader, Select } from "@/components/ui/primitives";
import { TicketWorkspace, type TicketT } from "@/pages/SupportPage";

type Tenant = { id: string; name: string };

export default function PilotSupportPage() {
  const [status, setStatus] = useState("open");
  const [handledBy, setHandledBy] = useState("human");
  const [tenantId, setTenantId] = useState("");
  const [q, setQ] = useState("");
  const { data: tenants = [] } = useQuery({ queryKey: ["platform-tenants-brief"], queryFn: () => api<Tenant[]>("/platform/tenants") });
  const { data: queue } = useQuery({ queryKey: ["tickets", "platform", status, tenantId, handledBy],
    queryFn: () => api<{ counts: Record<string, number>; items: TicketT[] }>("/platform/support/tickets", { query: { state: status, tenant_id: tenantId || undefined, handled_by: handledBy } }) });
  const tickets = queue?.items ?? [];
  const { data: docs = [] } = useQuery({ queryKey: ["support-docs", tenantId, q], enabled: !!tenantId,
    queryFn: () => api<{ id: string; title: string; status: string; created_at: string }[]>(`/platform/support/tenants/${tenantId}/documents`, { query: { q: q || undefined } }) });
  return (
    <div className="space-y-5">
      <PageHeader title="Support — plateforme" description="L'agent support répond d'abord ; les tickets non résolus, ceux où l'utilisateur demande une personne et ceux que l'agent ne sait pas traiter arrivent ici."
                  actions={<>
                    <Select value={tenantId} onChange={(e) => setTenantId(e.target.value)} className="w-56"><option value="">Toutes les organisations</option>{tenants.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</Select>
                    <Select value={handledBy} onChange={(e) => setHandledBy(e.target.value)} className="w-56" aria-label="Qui traite">
                      <option value="human">À traiter par l'équipe ({queue?.counts.open_human ?? 0})</option>
                      <option value="agent">Avec l'agent support ({queue?.counts.open_agent ?? 0})</option>
                      <option value="all">Tous</option></Select>
                    <Select value={status} onChange={(e) => setStatus(e.target.value)} className="w-40"><option value="open">Tickets en cours</option><option value="closed">Tickets fermés</option><option value="all">Tous</option></Select>
                  </>} />
      <TicketWorkspace base="/platform/support/tickets" tickets={tickets} platform />
      {tenantId && (
        <Card>
          <CardHeader title="Contenu de l'organisation (lecture seule, consultation tracée)" actions={<Input placeholder="Rechercher un titre…" value={q} onChange={(e) => setQ(e.target.value)} className="w-64" />} />
          <ul className="max-h-80 divide-y overflow-y-auto text-sm">{docs.map((d) => (
            <li key={d.id} className="flex justify-between px-5 py-2"><span>{d.title}</span><span className="text-xs text-muted-foreground">{d.status} · {formatDateTime(d.created_at)}</span></li>))}
            {!docs.length && <li className="px-5 py-4 text-muted-foreground">Aucun document (ou support non activé pour cette organisation).</li>}</ul>
        </Card>)}
    </div>
  );
}
