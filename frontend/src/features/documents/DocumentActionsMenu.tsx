/** Everything one can do on a selected document, from one menu: type (recommended / chosen / new), re-run the
 *  extraction, start a workflow, who may see its type, download, binder (existing or new), external share with a
 *  message, lock (check-out) / unlock, history. Each action follows the person's permissions. */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Download, FolderArchive, GitBranch, History, KeyRound, Lock, LockOpen, MoreHorizontal, Plus, RefreshCw, Share2, Tags,
} from "lucide-react";
import { api, downloadFile } from "@/api/client";
import { t } from "@/i18n";
import { useCan, useSessionStore } from "@/stores/session";
import { useDocument } from "@/hooks/queries";
import { useFeatures } from "@/hooks/features";
import type { DocumentDetail } from "@/types/api";
import { cn } from "@/utils/format";
import { Button, Input, Select, Spinner } from "@/components/ui/primitives";
import { Dialog, DropdownContent, DropdownItem, DropdownMenu, DropdownSeparator, DropdownTrigger } from "@/components/ui/overlay";
import { TypeRecommendation } from "@/features/documents/TypeRecommendation";
import { WorkflowOffer } from "@/features/workflows/WorkflowOffer";
import { ShareDialog, type ShareTarget } from "@/features/sharing/ShareDialog";
import { HistoryPanel } from "@/features/viewer/CollabPanels";

type Open = null | "type" | "new-type" | "workflow" | "access" | "binder" | "history";

export function DocumentActionsMenu({ id, size = "sm", label = true }: { id: string; size?: "sm" | "default"; label?: boolean }) {
  const can = useCan();
  const hasModule = useFeatures();
  const me = useSessionStore((s) => s.session?.user.id);
  const qc = useQueryClient();
  const doc = useDocument(id);
  const [open, setOpen] = useState<Open>(null);
  const [share, setShare] = useState<ShareTarget | null>(null);
  const d = doc.data;
  const refresh = () => { qc.invalidateQueries({ queryKey: ["document", id] }); qc.invalidateQueries({ queryKey: ["documents"] }); qc.invalidateQueries({ queryKey: ["workspace"] }); qc.invalidateQueries({ queryKey: ["explorer"] }); };
  const run = async (fn: () => Promise<unknown>, ok: string) => { try { await fn(); toast.success(ok); refresh(); } catch (e) { toast.error((e as Error).message); } };
  if (!d) return <Button size={size} variant="outline" disabled><MoreHorizontal className="size-4" /></Button>;
  const lockedByMe = d.checked_out_by === me;
  const update = can("document:update");

  return (
    <>
      <DropdownMenu>
        <DropdownTrigger asChild>
          <Button size={size} variant="outline" data-testid="doc-actions" aria-label={t("Actions sur le document")}>
            <MoreHorizontal className="size-4" />{label && ` ${t("Actions")}`}
          </Button>
        </DropdownTrigger>
        <DropdownContent align="end" className="w-64">
          {update && <DropdownItem onSelect={() => setOpen("type")}><Tags /> {t("Affecter à un type de document")}</DropdownItem>}
          {update && <DropdownItem onSelect={() => setOpen("new-type")}><Plus /> {t("Créer un nouveau type de document")}</DropdownItem>}
          {update && <DropdownItem onSelect={() => run(() => api(`/documents/${id}/reprocess`, { method: "POST" }), t("Extraction relancée : OCR et métadonnées en cours"))}><RefreshCw /> {t("Relancer l'extraction")}</DropdownItem>}
          {update && can("workflow:read") && hasModule("workflows") && <DropdownItem onSelect={() => setOpen("workflow")}><GitBranch /> {t("Affecter à un workflow")}</DropdownItem>}
          {can("role:read") && <DropdownItem onSelect={() => setOpen("access")}><KeyRound /> {t("Autorisations de ce type")}</DropdownItem>}
          <DropdownSeparator />
          {can("document:download") && <DropdownItem onSelect={() => downloadFile(`/documents/${id}/download`, d.original_file_name).catch((e) => toast.error((e as Error).message))}><Download /> {t("Télécharger")}</DropdownItem>}
          {update && <DropdownItem onSelect={() => setOpen("binder")}><FolderArchive /> {t("Ajouter à un classeur")}</DropdownItem>}
          {can("document:share") && hasModule("sharing") && <DropdownItem onSelect={() => setShare({ kind: "documents", documents: [{ id, title: d.title }] })}><Share2 /> {t("Partager à une personne externe")}</DropdownItem>}
          <DropdownSeparator />
          {update && !d.checked_out_by && <DropdownItem onSelect={() => run(() => api(`/documents/${id}/checkout`, { method: "POST" }), t("Document verrouillé (extrait) : vous seul pouvez le modifier"))}><Lock /> {t("Verrouiller (extraire)")}</DropdownItem>}
          {update && d.checked_out_by && (lockedByMe || can("document:delete")) && <DropdownItem onSelect={() => run(() => api(`/documents/${id}/checkin`, { method: "POST", query: lockedByMe ? undefined : { force: true } }), t("Document déverrouillé"))}><LockOpen /> {lockedByMe ? t("Déverrouiller (restituer)") : t("Forcer le déverrouillage")}</DropdownItem>}
          <DropdownItem onSelect={() => setOpen("history")}><History /> {t("Historique")}</DropdownItem>
        </DropdownContent>
      </DropdownMenu>

      {(open === "type" || open === "new-type") && (
        <Dialog open onOpenChange={(o) => !o && setOpen(null)} title={open === "type" ? t("Type de document") : t("Nouveau type de document")} description={d.title}>
          <TypeRecommendation doc={d} forceEdit startCreating={open === "new-type"} onDone={() => setOpen(null)} />
        </Dialog>
      )}
      {open === "workflow" && (
        <Dialog open onOpenChange={(o) => !o && setOpen(null)} title={t("Affecter à un workflow")} description={d.title}>
          <WorkflowOffer documentId={id} direct />
        </Dialog>
      )}
      {open === "access" && <AccessDialog doc={d} onClose={() => setOpen(null)} />}
      {open === "binder" && <BinderDialog doc={d} onClose={() => { setOpen(null); refresh(); }} />}
      {open === "history" && (
        <Dialog open onOpenChange={(o) => !o && setOpen(null)} title={t("Historique")} description={d.title} size="lg">
          <div className="max-h-[65vh] overflow-y-auto"><HistoryPanel docId={id} /></div>
        </Dialog>
      )}
      <ShareDialog target={share} onClose={() => setShare(null)} />
    </>
  );
}

type AccessView = { document_type: { id: string; name: string } | null; roles: { id: string; name: string; reads_documents: boolean; all_types: boolean; has_access: boolean; locked: boolean }[] };

function AccessDialog({ doc, onClose }: { doc: DocumentDetail; onClose: () => void }) {
  const can = useCan();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["type-access", doc.id], queryFn: () => api<AccessView>(`/documents/${doc.id}/type-access`) });
  const [busy, setBusy] = useState<string | null>(null);
  const toggle = async (role: string, grant: boolean) => {
    setBusy(role);
    try { const r = await api<AccessView>(`/documents/${doc.id}/type-access`, { method: "PUT", body: { role_id: role, grant } }); qc.setQueryData(["type-access", doc.id], r); toast.success(grant ? t("Accès accordé") : t("Accès retiré")); }
    catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  const typeName = q.data?.document_type?.name ?? t("Documents non classés");
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={t("Autorisations")} description={`${t("Qui peut voir les documents du type")} « ${typeName} »`}>
      {q.isLoading ? <Spinner /> : (
        <ul className="divide-y rounded-xl border" data-testid="type-access">
          {q.data?.roles.filter((r) => r.reads_documents).map((r) => (
            <li key={r.id} className="flex items-center gap-3 px-3 py-2.5">
              <KeyRound className="size-4 text-muted-foreground" />
              <div className="min-w-0 flex-1"><div className="text-sm font-medium">{r.name}</div>
                <div className="text-[11px] text-muted-foreground">{r.locked ? t("Voit toujours tout") : r.all_types ? t("Voit actuellement tous les types") : t("Accès limité à certains types")}</div></div>
              <button disabled={!can("role:update") || r.locked || busy === r.id} onClick={() => toggle(r.id, !r.has_access)} role="switch" aria-checked={r.has_access}
                      className={cn("relative h-6 w-11 rounded-full transition disabled:opacity-50", r.has_access ? "bg-primary" : "bg-muted-foreground/30")}>
                <span className={cn("absolute top-0.5 size-5 rounded-full bg-white shadow transition", r.has_access ? "left-[22px]" : "left-0.5")} />
              </button>
            </li>
          ))}
        </ul>
      )}
      <p className="mt-3 text-xs text-muted-foreground">{can("role:update") ? t("Le changement vaut pour tous les documents de ce type et pour chaque membre du rôle.") : t("Lecture seule : seul un administrateur des rôles peut modifier ces autorisations.")}</p>
    </Dialog>
  );
}

function BinderDialog({ doc, onClose }: { doc: DocumentDetail; onClose: () => void }) {
  const binders = useQuery({ queryKey: ["binders"], queryFn: () => api<{ binder: string; document_type: string; count: number }[]>("/documents/binders/list") });
  const names = [...new Set((binders.data ?? []).map((b) => b.binder))];
  const [mode, setMode] = useState<"existing" | "new">("existing");
  const [existing, setExisting] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const target = mode === "existing" ? existing : name.trim();
  const save = async () => {
    setBusy(true);
    try {
      const r = await api<{ binder: string; new: boolean }>(`/documents/${doc.id}/binder`, { method: "POST", body: { name: target } });
      toast.success(r.new ? `${t("Nouveau classeur créé")} : ${r.binder}` : `${t("Ajouté au classeur")} : ${r.binder}`); onClose();
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={t("Ajouter à un classeur")} description={doc.binder ? `${t("Classeur actuel")} : ${doc.binder}` : doc.title}
            footer={<><Button variant="outline" onClick={onClose}>{t("Annuler")}</Button><Button onClick={save} loading={busy} disabled={!target} data-testid="binder-save">{t("Ajouter")}</Button></>}>
      <div className="space-y-3" data-testid="binder-dialog">
        <p className="text-sm font-medium">{t("Dans un classeur existant, ou un nouveau ?")}</p>
        {(["existing", "new"] as const).map((m) => (
          <label key={m} className={cn("block cursor-pointer rounded-xl border p-3 transition", mode === m ? "border-primary bg-primary/[0.05]" : "hover:border-primary/40")}>
            <div className="flex items-center gap-2 text-sm font-medium">
              <input type="radio" name="binder-mode" checked={mode === m} onChange={() => setMode(m)} />
              {m === "existing" ? t("Classeur existant") : t("Nouveau classeur")}
            </div>
            {mode === m && m === "existing" && (
              <Select className="mt-2" value={existing} onChange={(e) => setExisting(e.target.value)} aria-label={t("Classeur")}>
                <option value="">{names.length ? t("Choisir un classeur…") : t("Aucun classeur pour l'instant")}</option>
                {names.map((n) => <option key={n} value={n}>{n}</option>)}
              </Select>
            )}
            {mode === m && m === "new" && <Input className="mt-2" autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder={t("Nom du classeur (ex. Dossier client Dupont 2027)")} maxLength={300} />}
          </label>
        ))}
      </div>
    </Dialog>
  );
}
