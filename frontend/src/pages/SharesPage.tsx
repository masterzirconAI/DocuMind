import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, Download, Eye, Filter, KeyRound, Share2 } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { useCan } from "@/stores/session";
import type { ExternalShareT } from "@/types/api";
import { formatDateTime, timeAgo } from "@/utils/format";
import { Badge, Button, Card, EmptyState, PageHeader, SwitchField } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";

type Access = { action: string; document_title: string | null; ip_address: string | null; created_at: string };
const ACTION: Record<string, string> = { open: "Ouverture du lien", view: "Consultation", download: "Téléchargement", unlock_failed: "Mot de passe erroné" };
const STATUS = { active: { label: "Actif", tone: "green" }, expired: { label: "Expiré", tone: "neutral" }, revoked: { label: "Révoqué", tone: "red" } } as const;

export default function SharesPage() {
  const can = useCan();
  const qc = useQueryClient();
  const admin = can("tenant_settings:administer");
  const [all, setAll] = useState(false);
  const { data: shares = [] } = useQuery({ queryKey: ["shares", all], queryFn: () => api<ExternalShareT[]>("/shares", { query: { all } }) });
  const [log, setLog] = useState<{ share: ExternalShareT; items: Access[] } | null>(null);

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
      {shares.length === 0 ? (
        <Card><EmptyState icon={Share2} title="Aucun partage" description="Depuis la liste des documents, sélectionnez un ou plusieurs fichiers puis « Partager »." /></Card>
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="border-b bg-muted/40 text-xs text-muted-foreground">
              <tr>
                <th className="px-4 py-2.5 text-left font-medium">Destinataire</th>
                <th className="px-4 py-2.5 text-left font-medium">Contenu</th>
                <th className="px-4 py-2.5 text-left font-medium">Statut</th>
                <th className="hidden px-4 py-2.5 text-left font-medium md:table-cell">Accès</th>
                <th className="w-40" />
              </tr>
            </thead>
            <tbody className="divide-y">
              {shares.map((s) => (
                <tr key={s.id}>
                  <td className="px-4 py-3">
                    <div className="font-medium">{s.recipient_name ?? s.recipient_email}</div>
                    <div className="text-xs text-muted-foreground">{s.recipient_name ? `${s.recipient_email} · ` : ""}par {s.created_by_name} {timeAgo(s.created_at)}</div>
                  </td>
                  <td className="max-w-xs px-4 py-3">
                    {s.mode === "documents" ? (
                      s.document_ids.length === 1
                        ? <Link to={`/documents/${s.document_ids[0]}`} className="truncate hover:underline">{s.document_titles[0] ?? "Document"}</Link>
                        : <span className="block truncate">{s.document_ids.length} documents · {s.document_titles.join(", ")}</span>
                    ) : <span className="flex items-center gap-1"><Filter className="size-3.5" /> Filtre {Object.keys(s.filter).join(" + ")}</span>}
                    <div className="mt-0.5 flex gap-2 text-xs text-muted-foreground">
                      {s.allow_download ? <span className="flex items-center gap-1"><Download className="size-3" /> téléchargement</span> : <span className="flex items-center gap-1"><Eye className="size-3" /> lecture seule</span>}
                      {s.password_protected && <span className="flex items-center gap-1"><KeyRound className="size-3" /> mot de passe</span>}
                    </div>
                  </td>
                  <td className="px-4 py-3">
                    <Badge tone={STATUS[s.status].tone}>{STATUS[s.status].label}</Badge>
                    <div className="mt-0.5 text-xs text-muted-foreground">{s.status === "active" ? `expire le ${formatDateTime(s.expires_at)}` : ""}</div>
                  </td>
                  <td className="hidden px-4 py-3 text-xs text-muted-foreground md:table-cell">
                    {s.access_count} · {s.last_accessed_at ? `dernier ${timeAgo(s.last_accessed_at)}` : "jamais ouvert"}
                  </td>
                  <td className="px-4 py-3 text-right">
                    <div className="flex justify-end gap-1">
                      <Button size="sm" variant="ghost" onClick={() => openLog(s)}>Journal</Button>
                      {s.status === "active" && <Button size="sm" variant="outline" onClick={() => revoke(s)}><Ban /> Révoquer</Button>}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
      <Dialog open={!!log} onOpenChange={(o) => !o && setLog(null)} title={`Journal d'accès — ${log?.share.recipient_email ?? ""}`} size="lg">
        {log && (log.items.length === 0 ? <p className="text-sm text-muted-foreground">Le lien n'a pas encore été ouvert.</p> : (
          <ul className="divide-y text-sm">
            {log.items.map((a, i) => (
              <li key={i} className="flex justify-between gap-3 py-2">
                <span>{ACTION[a.action] ?? a.action}{a.document_title ? ` — ${a.document_title}` : ""}</span>
                <span className="shrink-0 text-xs text-muted-foreground">{formatDateTime(a.created_at)}{a.ip_address ? ` · ${a.ip_address}` : ""}</span>
              </li>
            ))}
          </ul>
        ))}
      </Dialog>
    </div>
  );
}
