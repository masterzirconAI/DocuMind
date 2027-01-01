/** After OCR: the document type the system recommends (from the document's text), other likely types, any existing
 *  type chosen by hand, or a new type named by the person. */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Check, Loader2, Pencil, Plus, Sparkles, Tags } from "lucide-react";
import { api } from "@/api/client";
import { t } from "@/i18n";
import { useCan } from "@/stores/session";
import { useDocumentTypes } from "@/hooks/queries";
import type { DocumentDetail } from "@/types/api";
import { cn } from "@/utils/format";
import { Button, Input, Select } from "@/components/ui/primitives";

type Suggestion = { id: string; name: string; color: string | null; confidence: number; reasons: string[]; current: boolean };
type Result = { suggestions: Suggestion[]; best: Suggestion | null; has_text: boolean };

export function TypeRecommendation({ doc, forceEdit = false, startCreating = false, onDone }: { doc: DocumentDetail; forceEdit?: boolean; startCreating?: boolean; onDone?: () => void }) {
  const can = useCan();
  const qc = useQueryClient();
  const types = useDocumentTypes();
  const [editing, setEditing] = useState(forceEdit || !doc.document_type);
  const [creating, setCreating] = useState(startCreating);
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const sug = useQuery({ queryKey: ["type-suggestions", doc.id], queryFn: () => api<Result>(`/documents/${doc.id}/type-suggestions`) });
  const canEdit = can("document:update");

  const refresh = () => {
    for (const key of [["document", doc.id], ["discovery", doc.id], ["type-suggestions", doc.id], ["startable-workflows", doc.id], ["document-types"]])
      qc.invalidateQueries({ queryKey: key });
  };
  const apply = async (id: string, label: string) => {
    setBusy(id);
    try { await api(`/documents/${doc.id}`, { method: "PATCH", body: { document_type_id: id } }); toast.success(`${t("Type appliqué")} : ${label}`); setEditing(false); refresh(); onDone?.(); }
    catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  const create = async () => {
    setBusy("new");
    try {
      const r = await api<{ name: string }>(`/documents/${doc.id}/new-type`, { method: "POST", body: { name: name.trim(), description: desc.trim() || null } });
      toast.success(`${t("Nouveau type créé et appliqué")} : ${r.name}`);
      setCreating(false); setEditing(false); setName(""); setDesc(""); refresh(); onDone?.();
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };

  if (!editing && doc.document_type) {
    return (
      <div className="flex items-center gap-2.5 rounded-xl border bg-card px-3 py-2.5" data-testid="type-current">
        <span className="size-2.5 rounded-full" style={{ background: doc.document_type.color || "hsl(var(--primary))" }} />
        <div className="min-w-0 flex-1"><div className="text-xs text-muted-foreground">{t("Type de document")}</div>
          <div className="truncate text-sm font-semibold">{doc.document_type.name}</div></div>
        {canEdit && <Button size="sm" variant="ghost" onClick={() => setEditing(true)}><Pencil className="size-3.5" /> {t("Changer")}</Button>}
      </div>
    );
  }
  const best = sug.data?.best;
  const others = (sug.data?.suggestions ?? []).filter((s) => s.id !== best?.id);
  return (
    <div className="overflow-hidden rounded-xl border border-violet-500/30 bg-gradient-to-br from-violet-500/[0.07] to-primary/[0.04]" data-testid="type-reco">
      <div className="flex items-start gap-3 p-3.5">
        <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-violet-500/15 text-violet-600"><Tags className="size-4" /></span>
        <div className="min-w-0 flex-1">
          <div className="text-sm font-semibold">{t("Quel type de document ?")}</div>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {sug.isLoading ? t("Analyse du texte lu par l'OCR…") : best ? t("D'après son contenu, ce document ressemble à un type existant.")
              : sug.data?.has_text ? t("Aucun type existant ne correspond clairement : choisissez-en un ou créez-le.")
              : t("Pas de texte lisible sur ce document : choisissez le type vous-même.")}
          </p>
        </div>
      </div>
      <div className="space-y-3 border-t border-violet-500/15 bg-card/60 p-3">
        {sug.isLoading && <div className="flex items-center gap-2 text-xs text-muted-foreground"><Loader2 className="size-3.5 animate-spin" /> {t("Recherche du type…")}</div>}
        {best && (
          <div className="rounded-lg border border-violet-500/40 bg-background p-3" data-testid="type-best">
            <div className="flex items-center gap-2">
              <Sparkles className="size-4 shrink-0 text-violet-600" />
              <span className="min-w-0 flex-1 truncate text-sm font-semibold">{best.name}</span>
              <span className="rounded-full bg-violet-500/10 px-2 py-0.5 text-xs font-semibold tabular-nums text-violet-700 dark:text-violet-300">{best.confidence} %</span>
            </div>
            <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-muted"><div className="h-full rounded-full bg-violet-500" style={{ width: `${best.confidence}%` }} /></div>
            {best.reasons.length > 0 && <ul className="mt-2 space-y-0.5 text-[11px] text-muted-foreground">{best.reasons.map((r) => <li key={r}>• {r}</li>)}</ul>}
            {canEdit && (
              <Button size="sm" className="mt-2.5 w-full" onClick={() => apply(best.id, best.name)} loading={busy === best.id} data-testid="type-accept">
                <Check className="size-3.5" /> {best.current ? t("Confirmer ce type") : t("Utiliser ce type")}
              </Button>
            )}
          </div>
        )}
        {others.length > 0 && (
          <div>
            <div className="mb-1.5 text-[11px] font-medium text-muted-foreground">{best ? t("Autres possibilités") : t("Types possibles")}</div>
            <div className="flex flex-wrap gap-1.5">
              {others.map((s) => (
                <button key={s.id} disabled={!canEdit || !!busy} onClick={() => apply(s.id, s.name)}
                        className="inline-flex items-center gap-1.5 rounded-full border bg-background px-2.5 py-1 text-xs font-medium transition hover:border-primary/50 disabled:opacity-60">
                  <span className="size-2 rounded-full" style={{ background: s.color || "hsl(var(--muted-foreground))" }} />{s.name}
                  <span className="tabular-nums text-muted-foreground">{s.confidence} %</span>
                </button>
              ))}
            </div>
          </div>
        )}
        {canEdit && (
          <div>
            <div className="mb-1.5 text-[11px] font-medium text-muted-foreground">{t("Ou choisissez vous-même")}</div>
            <Select value="" onChange={(e) => { const ty = types.data?.find((x) => x.id === e.target.value); if (ty) void apply(ty.id, ty.name); }}
                    aria-label={t("Type documentaire")} className="h-9 text-sm" data-testid="type-manual">
              <option value="">{t("Tous les types existants…")}</option>
              {(types.data ?? []).filter((x) => x.is_active).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </Select>
          </div>
        )}
        {canEdit && (creating ? (
          <div className="space-y-2 rounded-lg border border-dashed p-3" data-testid="type-create">
            <Input autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder={t("Nom du nouveau type (ex. Attestation de formation)")} maxLength={120} />
            <Input value={desc} onChange={(e) => setDesc(e.target.value)} placeholder={t("Mots-clés pour reconnaître ce type (facultatif)")} maxLength={300} />
            <div className="flex gap-2">
              <Button size="sm" className="flex-1" onClick={create} loading={busy === "new"} disabled={name.trim().length < 2} data-testid="type-create-save">{t("Créer et appliquer")}</Button>
              <Button size="sm" variant="ghost" onClick={() => setCreating(false)}>{t("Annuler")}</Button>
            </div>
            <p className="text-[11px] text-muted-foreground">{t("Le type est créé tout de suite pour ce document ; un administrateur pourra ensuite lui ajouter des champs et un workflow.")}</p>
          </div>
        ) : (
          <button onClick={() => setCreating(true)} className={cn("flex w-full items-center justify-center gap-1.5 rounded-lg border border-dashed py-2 text-xs font-medium text-primary transition hover:bg-primary/5")} data-testid="type-create-open">
            <Plus className="size-3.5" /> {t("Créer un nouveau type de document")}
          </button>
        ))}
        {doc.document_type && <button className="w-full text-center text-xs text-muted-foreground hover:underline" onClick={() => setEditing(false)}>{t("Garder")} « {doc.document_type.name} »</button>}
      </div>
    </div>
  );
}
