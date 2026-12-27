import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, Ban, Clock, Download, Eye, FileText, Filter, KeyRound, Search, Share2, ShieldAlert } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { useCan } from "@/stores/session";
import type { ExternalShareT } from "@/types/api";
import { formatDateTime, timeAgo } from "@/utils/format";
import { Avatar, Badge, Button, Card, EmptyState, Input, PageHeader, StatCard, SwitchField, Tabs } from "@/components/ui/primitives";
import { cn } from "@/utils/format";
import { Dialog } from "@/components/ui/overlay";

type Access = { action: string; document_title: string | null; ip_address: string | null; created_at: string };
const ACTION: Record<string, string> = { open: "Ouverture du lien", view: "Consultation", download: "Téléchargement", unlock_failed: "Mot de passe erroné" };
const STATUS = { active: { label: "Actif", tone: "green" }, expired: { label: "Expiré", tone: "neutral" }, revoked: { label: "Révoqué", tone: "red" } } as const;

export default function SharesPage() {
  const can = useCan();
  const qc = useQueryClient();
  const admin = can("tenant_settings:administer");
  const [all, setAll] = useState(false);
  const { data: settings } = useQuery({ queryKey: ["sharing-settings"], queryFn: () => api<{ module_enabled: boolean; external_enabled: boolean; has_licence: boolean; can_share: boolean }>("/shares/settings") });
  const toggleExternal = async (on: boolean) => {
    try { await api("/shares/settings", { method: "PUT", body: { external_enabled: on } }); qc.invalidateQueries({ queryKey: ["sharing-settings"] });
          toast.success(on ? "Partage externe activé pour l'organisation" : "Partage externe désactivé : les liens existants sont suspendus"); }
    catch (e) { toast.error((e as Error).message); }
  };
  const { data: shares = [] } = useQuery({ queryKey: ["shares", all], queryFn: () => api<ExternalShareT[]>("/shares", { query: { all } }) });
  const [log, setLog] = useState<{ share: ExternalShareT; items: Access[] } | null>(null);
  const [status, setStatus] = useState<"all" | "active" | "expired" | "revoked">("active");
  const [q, setQ] = useState("");
  const counts = { active: shares.filter((s) => s.status === "active").length, expired: shares.filter((s) => s.status === "expired").length,
                   revoked: shares.filter((s) => s.status === "revoked").length };
  const risky = shares.filter((s) => s.status === "active" && s.allow_download && !s.password_protected).length;
  const accesses = shares.reduce((n, s) => n + s.access_count, 0);
  const shown = shares.filter((s) => (status === "all" || s.status === status)
    && (!q || `${s.recipient_email} ${s.recipient_name ?? ""} ${s.document_titles.join(" ")}`.toLowerCase().includes(q.toLowerCase())));

  const revoke = async (s: ExternalShareT) => {
    try {
      await api(`/shares/${s.id}/revoke`, { method: "POST" });
      toast.success("Lien révoqué");
      qc.invalidateQueries({ queryKey: ["shares"] });
    } catch (e) {
      toast.error((e as Error).message);
    }
  };
  const openLog = async (s: ExternalShareT) => setLog({ share: s, items: await api<Access[]>(`/shares/${s.id}/accesses`) });

  return (
    <div>
      <PageHeader title="Partages externes" description="Liens envoyés à des personnes extérieures : accès, expiration, révocation."
                  actions={admin && <SwitchField checked={all} onChange={setAll} label="Toute l'organisation" />} />
      {settings && (
        <Card className="mb-5 flex flex-wrap items-center gap-4 p-4">
          <ShieldAlert className="size-5 text-primary" />
          <div className="min-w-0 flex-1 text-sm">
            <p className="font-medium">Partage avec des personnes sans accès à la plateforme</p>
            <p className="text-xs text-muted-foreground">
              Trois conditions : module activé par le Pilote ({settings.module_enabled ? "oui" : "non"}), option activée par l'administrateur ({settings.external_enabled ? "oui" : "non"}),
              licence de l'utilisateur ({settings.has_licence ? "oui" : "non"}). Couvre les liens de consultation et les affectations à des personnes externes.
            </p>
          </div>
          {admin && settings.module_enabled && <SwitchField checked={settings.external_enabled} onChange={toggleExternal} label="Activé pour l'organisation" />}
        </Card>
      )}

      {shares.length > 0 && (
        <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <StatCard label="Liens actifs" value={counts.active} icon={Share2} tone="violet" hint={`${counts.expired} expiré(s) · ${counts.revoked} révoqué(s)`} />
          <StatCard label="Accès enregistrés" value={accesses} icon={Activity} tone="blue" hint="Ouvertures, consultations, téléchargements" />
          <StatCard label="Téléchargement sans mot de passe" value={risky} icon={ShieldAlert} tone={risky ? "amber" : "emerald"} hint={risky ? "Liens actifs à sécuriser" : "Tous les liens sont protégés"} />
          <StatCard label="Jamais ouverts" value={shares.filter((s) => s.status === "active" && !s.last_accessed_at).length} icon={Clock} tone="cyan" hint="Liens actifs sans consultation" />
        </div>
      )}
      {shares.length === 0 ? (
        <Card><EmptyState icon={Share2} title="Aucun partage" description="Depuis la liste des documents, sélectionnez un ou plusieurs fichiers puis « Partager »." /></Card>
      ) : (
        <Card>
          <div className="flex flex-wrap items-center gap-3 border-b border-border/70 p-4">
            <Tabs value={status} onChange={setStatus} items={[{ value: "active", label: "Actifs", count: counts.active }, { value: "expired", label: "Expirés", count: counts.expired },
                                                              { value: "revoked", label: "Révoqués", count: counts.revoked }, { value: "all", label: "Tous" }]} />
            <Input icon={Search} placeholder="Destinataire ou document" value={q} onChange={(e) => setQ(e.target.value)} className="ml-auto w-64" />
          </div>
          {shown.length === 0 ? <EmptyState icon={Search} title="Aucun lien dans cette vue" /> : (
            <ul className="divide-y divide-border/60">
              {shown.map((s) => (
                <li key={s.id} className={cn("flex flex-wrap items-center gap-4 px-4 py-3.5", s.status !== "active" && "opacity-70")}>
                  <Avatar name={s.recipient_name ?? s.recipient_email} />
                  <div className="min-w-0 flex-1 basis-56">
                    <div className="truncate font-medium">{s.recipient_name ?? s.recipient_email}</div>
                    <div className="truncate text-xs text-muted-foreground">{s.recipient_name ? `${s.recipient_email} · ` : ""}par {s.created_by_name} {timeAgo(s.created_at)}</div>
                  </div>
                  <div className="min-w-0 flex-1 basis-64">
                    <div className="flex items-center gap-1.5 text-sm">
                      {s.mode === "documents" ? <FileText className="size-3.5 shrink-0 text-muted-foreground" /> : <Filter className="size-3.5 shrink-0 text-muted-foreground" />}
                      {s.mode === "documents" ? (
                        s.document_ids.length === 1
                          ? <Link to={`/documents/${s.document_ids[0]}`} className="truncate hover:underline">{s.document_titles[0] ?? "Document"}</Link>
                          : <span className="truncate">{s.document_ids.length} documents · {s.document_titles.join(", ")}</span>
                      ) : <span className="truncate">Filtre {Object.keys(s.filter).join(" + ")}</span>}
                    </div>
                    <div className="mt-1 flex flex-wrap gap-1.5">
                      {s.allow_download ? <Badge tone="amber"><Download className="size-3" /> Téléchargement</Badge> : <Badge tone="neutral"><Eye className="size-3" /> Lecture seule</Badge>}
                      {s.password_protected && <Badge tone="green"><KeyRound className="size-3" /> Mot de passe</Badge>}
                    </div>
                  </div>
                  <div className="w-40 text-xs">
                    <Badge tone={STATUS[s.status].tone}>{STATUS[s.status].label}</Badge>
                    <div className="mt-1 text-muted-foreground">{s.status === "active" ? `jusqu'au ${formatDateTime(s.expires_at)}` : ""}</div>
                  </div>
                  <div className="hidden w-36 text-xs text-muted-foreground lg:block">
                    <div><b className="text-foreground tabular-nums">{s.access_count}</b> accès</div>
                    <div>{s.last_accessed_at ? `dernier ${timeAgo(s.last_accessed_at)}` : "jamais ouvert"}</div>
                  </div>
                  <div className="flex gap-1">
                    <Button size="sm" variant="ghost" onClick={() => openLog(s)}><Activity /> Journal</Button>
                    {s.status === "active" && <Button size="sm" variant="outline" onClick={() => revoke(s)}><Ban /> Révoquer</Button>}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}
      <Dialog open={!!log} onOpenChange={(o) => !o && setLog(null)} title={`Journal d'accès — ${log?.share.recipient_email ?? ""}`} size="lg">
        {log && (log.items.length === 0 ? <p className="text-sm text-muted-foreground">Le lien n'a pas encore été ouvert.</p> : (
          <ol className="relative space-y-3 border-l border-border pl-5 text-sm">
            {log.items.map((a, i) => (
              <li key={i} className="flex justify-between gap-3">
                <span className={cn("absolute -left-[5px] mt-1.5 size-2.5 rounded-full ring-4 ring-card", a.action === "unlock_failed" ? "bg-destructive" : a.action === "download" ? "bg-amber-500" : "bg-primary/70")} />
                <span>{ACTION[a.action] ?? a.action}{a.document_title ? ` — ${a.document_title}` : ""}</span>
                <span className="shrink-0 text-xs text-muted-foreground">{formatDateTime(a.created_at)}{a.ip_address ? ` · ${a.ip_address}` : ""}</span>
              </li>
            ))}
          </ol>
        ))}
      </Dialog>
    </div>
  );
}
