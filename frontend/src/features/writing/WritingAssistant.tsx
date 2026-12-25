import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Eye, FilePlus2, PenLine, RotateCcw, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { useDocumentTypes, useFolders } from "@/hooks/queries";
import { Badge, Button, Field, Input, Select, Textarea } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";
import { LANGS } from "@/features/TranslationPanel";

type Draft = { title: string; body: string; metadata: Record<string, unknown>; document_type_id: string };

/** Victor writes a new document from instructions with the template of the chosen type; the user edits, previews and validates. */
export function WritingAssistant({ initialTypeId, sourceDocumentId, onDone }: { initialTypeId?: string; sourceDocumentId?: string; onDone?: () => void }) {
  const nav = useNavigate();
  const { data: types = [] } = useDocumentTypes();
  const { data: folders = [] } = useFolders();
  const [typeId, setTypeId] = useState(initialTypeId ?? "");
  const [instructions, setInstructions] = useState("");
  const [language, setLanguage] = useState("fr");
  const [folderId, setFolderId] = useState("");
  const [busy, setBusy] = useState<"draft" | "preview" | "create" | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [pdf, setPdf] = useState<string | null>(null);
  const type = useMemo(() => types.find((t) => t.id === (draft?.document_type_id ?? typeId)), [types, typeId, draft]);
  useEffect(() => () => { if (pdf) URL.revokeObjectURL(pdf); }, [pdf]);

  const write = async () => {
    setBusy("draft");
    try {
      setDraft(await api<Draft>("/writing/draft", { method: "POST", body: { document_type_id: typeId, instructions, language, source_document_id: sourceDocumentId ?? null } }));
      setPdf(null);
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  const body = () => draft && { ...draft, folder_id: folderId || null, tags: [] };
  const preview = async () => {
    setBusy("preview");
    try {
      const res = await api<Response>("/writing/preview", { method: "POST", body: body(), raw: true });
      if (!res.ok) throw new Error("Aperçu impossible");
      if (pdf) URL.revokeObjectURL(pdf);
      setPdf(URL.createObjectURL(await res.blob()));
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  const create = async () => {
    setBusy("create");
    try {
      const r = await api<{ id: string }>("/writing/create", { method: "POST", body: body() });
      toast.success("Document créé et classé");
      onDone?.();
      nav(`/documents/${r.id}`);
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };

  if (!draft) return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Type de document" required><Select value={typeId} onChange={(e) => setTypeId(e.target.value)}>
          <option value="">Choisir…</option>{types.filter((t) => t.is_active !== false).map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</Select></Field>
        <Field label="Langue"><Select value={language} onChange={(e) => setLanguage(e.target.value)}>{Object.entries(LANGS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select></Field>
        <Field label="Classer dans" optional><Select value={folderId} onChange={(e) => setFolderId(e.target.value)}><option value="">Sans dossier</option>{folders.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}</Select></Field>
      </div>
      <Field label="Ce que Victor doit rédiger" required hint="Destinataire, objet, éléments à inclure, ton. Les informations manquantes seront signalées [à compléter], jamais inventées.">
        <Textarea rows={6} value={instructions} onChange={(e) => setInstructions(e.target.value)}
                  placeholder="Ex. : un courrier de relance au fournisseur Atlas SARL pour la facture 2026-0042 de 1 500 € échue le 31/01, ton courtois mais ferme, délai de 8 jours." /></Field>
      {sourceDocumentId && <p className="text-xs text-muted-foreground">Le document ouvert sert de référence à Victor.</p>}
      <div className="flex justify-end"><Button onClick={write} disabled={!typeId || instructions.trim().length < 5 || busy !== null}>{busy === "draft" ? <Sparkles className="animate-pulse" /> : <PenLine />} Rédiger avec Victor</Button></div>
    </div>);

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <div className="space-y-3">
        <div className="flex items-center gap-2"><Badge tone="blue">Brouillon de Victor</Badge><span className="text-xs text-muted-foreground">{type?.name} · relisez et corrigez avant de valider</span></div>
        <Field label="Titre"><Input value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} /></Field>
        <Field label="Contenu" hint="# section · ## sous-section · - puce · **gras**"><Textarea rows={14} className="font-mono text-xs leading-5" value={draft.body} onChange={(e) => setDraft({ ...draft, body: e.target.value })} /></Field>
        {!!type?.fields.length && <div className="rounded-lg border p-3">
          <div className="mb-2 text-sm font-semibold">Métadonnées</div>
          <div className="grid gap-2 sm:grid-cols-2">{type.fields.filter((f) => f.data_type !== "calculated" && f.data_type !== "reference").map((f) => (
            <Field key={f.technical_name} label={f.display_name}>
              <Input type={f.data_type === "date" ? "date" : ["integer", "decimal", "currency"].includes(f.data_type) ? "number" : "text"} value={String(draft.metadata[f.technical_name] ?? "")}
                     onChange={(e) => setDraft({ ...draft, metadata: { ...draft.metadata, [f.technical_name]: e.target.value || undefined } })} /></Field>))}</div>
        </div>}
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="ghost" onClick={() => { setDraft(null); setPdf(null); }}><RotateCcw /> Recommencer</Button>
          <Button variant="outline" onClick={preview} disabled={busy !== null}><Eye /> Aperçu avec le modèle</Button>
          <Button onClick={create} disabled={busy !== null || !draft.title.trim()}><FilePlus2 /> Valider et créer le document</Button>
        </div>
      </div>
      <div className="min-h-[420px] overflow-hidden rounded-lg border bg-muted/30">
        {pdf ? <iframe title="Aperçu" src={pdf} className="h-full min-h-[620px] w-full" />
             : <div className="flex h-full min-h-[420px] items-center justify-center p-6 text-center text-sm text-muted-foreground">L'aperçu montre le document final, mis en page avec le modèle du type « {type?.name} ».</div>}
      </div>
    </div>);
}

export function WritingAssistantDialog({ open, onOpenChange, initialTypeId, sourceDocumentId }: { open: boolean; onOpenChange: (o: boolean) => void; initialTypeId?: string; sourceDocumentId?: string }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Rédiger avec Victor" size="xl">
      {open && <WritingAssistant initialTypeId={initialTypeId} sourceDocumentId={sourceDocumentId} onDone={() => onOpenChange(false)} />}
    </Dialog>);
}
