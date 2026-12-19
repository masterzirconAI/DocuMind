import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, CalendarPlus, Flame, ShieldCheck, Infinity as InfinityIcon } from "lucide-react";
import { api } from "@/api/client";
import { act } from "@/lib/act";
import { formatDate } from "@/utils/format";
import { Badge, Button, Card, EmptyState, Field, Input, PageHeader } from "@/components/ui/primitives";
import { ConfirmDialog, Dialog } from "@/components/ui/overlay";

type Item = { id: string; title: string; document_type: string | null; retention_until: string; retention_status: string; legal_hold: boolean; created_at: string };

/** Disposition queue: documents at the end of their retention period wait for an explicit decision. */
export default function RetentionPage() {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["retention-queue"], queryFn: () => api<{ items: Item[] }>("/retention/queue") });
  const items = data?.items ?? [];
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [destroy, setDestroy] = useState(false);
  const [extend, setExtend] = useState(false);
  const [months, setMonths] = useState(12);
  const ids = [...sel];
  const decide = (decision: string, extra: Record<string, unknown> = {}) =>
    act(() => api<{ done: number; skipped: unknown[] }>("/retention/decide", { method: "POST", body: { document_ids: ids, decision, ...extra } }),
        { ok: "Décision enregistrée", qc, keys: [["retention-queue"], ["documents"]] }).then(() => { setSel(new Set()); setDestroy(false); setExtend(false); });
  const toggle = (id: string) => setSel((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });

  return (
    <div>
      <PageHeader title="Conservation" description="Documents arrivés en fin de durée de conservation. Rien n'est détruit sans votre décision ; chaque décision est tracée dans le journal d'audit." />
      {items.length === 0 ? <Card><EmptyState icon={ShieldCheck} title="Aucun document en fin de conservation" description="Définissez les durées dans Types documentaires › Conservation." /></Card> : (
        <Card>
          <div className="flex flex-wrap items-center gap-2 border-b px-4 py-3 text-sm">
            <span className="font-medium">{sel.size} sélectionné(s)</span>
            <Button size="sm" variant="outline" disabled={!sel.size} onClick={() => setExtend(true)}><CalendarPlus /> Prolonger</Button>
            <Button size="sm" variant="outline" disabled={!sel.size} onClick={() => decide("archive")}><Archive /> Archiver</Button>
            <Button size="sm" variant="outline" disabled={!sel.size} onClick={() => decide("keep")}><InfinityIcon /> Conserver sans limite</Button>
            <Button size="sm" variant="destructive" disabled={!sel.size} onClick={() => setDestroy(true)}><Flame /> Détruire</Button>
          </div>
          <table className="w-full text-sm">
            <thead className="border-b bg-muted/40 text-xs text-muted-foreground"><tr>
              <th className="w-10 px-4 py-2"><input type="checkbox" aria-label="Tout sélectionner" checked={sel.size === items.length} onChange={(e) => setSel(new Set(e.target.checked ? items.map((i) => i.id) : []))} /></th>
              <th className="px-4 py-2 text-left font-medium">Document</th><th className="px-4 py-2 text-left font-medium">Type</th>
              <th className="px-4 py-2 text-left font-medium">Échéance</th><th className="px-4 py-2 text-left font-medium">Action prévue</th></tr></thead>
            <tbody className="divide-y">{items.map((i) => (
              <tr key={i.id}>
                <td className="px-4 py-2"><input type="checkbox" aria-label={`Sélectionner ${i.title}`} checked={sel.has(i.id)} onChange={() => toggle(i.id)} /></td>
                <td className="px-4 py-2"><Link to={`/documents/${i.id}`} className="font-medium hover:underline">{i.title}</Link></td>
                <td className="px-4 py-2 text-muted-foreground">{i.document_type ?? "—"}</td>
                <td className="px-4 py-2">{formatDate(i.retention_until)}</td>
                <td className="px-4 py-2"><Badge tone={i.retention_status === "pending_destruction" ? "red" : "amber"}>{i.retention_status === "pending_destruction" ? "Destruction proposée" : "Revue"}</Badge></td>
              </tr>))}</tbody>
          </table>
        </Card>)}
      <ConfirmDialog open={destroy} onOpenChange={setDestroy} destructive title={`Détruire définitivement ${sel.size} document(s) ?`}
                     description="Les documents, toutes leurs versions et leurs fichiers seront supprimés sans retour possible. Les documents sous blocage juridique sont ignorés."
                     confirmLabel="Détruire" onConfirm={() => decide("destroy")} />
      <Dialog open={extend} onOpenChange={setExtend} title="Prolonger la conservation"
              footer={<><Button variant="outline" onClick={() => setExtend(false)}>Annuler</Button><Button onClick={() => decide("extend", { extend_months: months })}>Prolonger</Button></>}>
        <Field label="Durée supplémentaire (mois)"><Input type="number" min={1} max={600} value={months} onChange={(e) => setMonths(Number(e.target.value))} /></Field>
      </Dialog>
    </div>
  );
}
