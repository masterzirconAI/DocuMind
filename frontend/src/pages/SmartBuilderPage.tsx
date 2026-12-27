import { useEffect, useMemo, useRef, useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle, ArrowDown, ArrowUp, Boxes, Check, CircleAlert, FileSpreadsheet, FolderTree, GitBranch, History, Layers, Lock, PenLine,
  Plus, RotateCcw, Rocket, ShieldAlert, ShieldCheck, Sparkles, Trash2, Upload, Wand2, X,
} from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { useDocumentTypes } from "@/hooks/queries";
import { cn, formatDate } from "@/utils/format";
import {
  Badge, Button, Card, CardHeader, ChoiceCard, EmptyState, Field, Input, PageHeader, Select, Spinner, SwitchField, Tabs, Textarea,
} from "@/components/ui/primitives";
import { StateMachineDesigner, type SMDefinition } from "@/features/workflows/StateMachineDesigner";
import { confirm } from "@/components/ui/confirm";

// ---------------------------------------------------------------------------------------------- types
type FieldDef = { technical_name: string; display_name: string; data_type: string; required: boolean; allowed_values: string[] | null;
                  description: string | null; sensitive: boolean; object_type_code: string | null };
type Entity = { code: string; name: string; description: string | null; classification_hints?: string | null; requires_validation?: boolean;
                protect?: boolean; fields: FieldDef[] };
type Draft = { mode: "additive" | "complete"; document_types: Entity[]; object_types: Entity[]; folders: string[];
               source: { kind: string; label?: string; ai?: boolean }; notes: string[]; history: { at: string; by: string; action: string }[];
               updated_at: string | null; updated_by: string | null };
type Rec = { id: string; severity: "high" | "medium" | "low"; title: string; detail: string; fix: Record<string, unknown> | null; source: "rule" | "ai";
             target: Record<string, unknown> };
type Change = { entity: string; action: string; code: string; label: string; details: string[] };
type Review = { errors: { path: string; message: string }[]; warnings: { path: string; message: string }[]; changes: Change[];
                summary: Record<string, number>; security: Rec[] };
type StructState = { draft: Draft | null; review: Review | null; ai: boolean; kinds: { value: string; label: string }[];
                     previous: { at: string; by: string } | null; import?: { used_ai: boolean; notes: string[] } };

type Aud = { kind: string; id?: string; code?: string; label?: string; unresolved?: boolean };
type WfState = { key: string; name: string; color: string; initial: boolean; final: boolean; outcome: "approved" | "rejected" | null;
                 document_status: string | null; on_hold: boolean; x: number; y: number; mail_template: { subject: string; body: string } | null };
type WfTrans = { key: string; name: string; from: string; to: string; allowed: Aud[]; notify: Aud[]; conditions: { field: string; op: string; value: unknown }[];
                 require_comment: boolean };
type Wf = { ref_id: string | null; name: string; description: string | null; document_type_code: string | null; trigger_mode: "manual" | "on_publish";
            states: WfState[]; transitions: WfTrans[] };
type WfDraft = { workflows: Wf[]; source: { kind: string; label?: string; ai?: boolean }; notes: string[]; history: { at: string; by: string; action: string }[];
                 updated_at: string | null; updated_by: string | null };
type WfReview = { workflows: { index: number; name: string; action: "add" | "update"; version: number; changes: string[]; errors: string[]; security: Rec[] }[];
                  errors: number };
type WfStateResp = { draft: WfDraft | null; review: WfReview | null; ai: boolean };

const SEV = { high: { label: "Important", cls: "bg-red-500/10 text-red-700 dark:text-red-300" }, medium: { label: "Conseillé", cls: "bg-amber-500/10 text-amber-700 dark:text-amber-300" },
              low: { label: "À considérer", cls: "bg-slate-500/10 text-slate-600 dark:text-slate-300" } };
const ACTION = { add: { label: "Ajout", cls: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300" }, update: { label: "Modification", cls: "bg-blue-500/10 text-blue-700 dark:text-blue-300" },
                 deactivate: { label: "Désactivation", cls: "bg-red-500/10 text-red-700 dark:text-red-300" }, keep: { label: "Conservé", cls: "bg-slate-500/10 text-slate-600" } };
const ENTITY = { document_type: "Type de document", object_type: "Référentiel", folder: "Dossier" };
const slug = (s: string) => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "").slice(0, 60) || "element";

// ---------------------------------------------------------------------------------------------- page
export default function SmartBuilderPage({ pilot = false }: { pilot?: boolean }) {
  const { tenantId } = useParams();
  const navigate = useNavigate();
  const [tab, setTab] = useState<"structure" | "workflows">("structure");
  const { data: tenants = [] } = useQuery({ queryKey: ["platform-tenants-brief"], enabled: pilot,
                                            queryFn: () => api<{ id: string; name: string } [] | { items: { id: string; name: string }[] }>("/platform/tenants")
                                              .then((r) => (Array.isArray(r) ? r : r.items)) });
  const base = pilot ? (tenantId ? `/platform/tenants/${tenantId}/builder` : null) : "/builder";
  const tenantName = tenants.find((t) => t.id === tenantId)?.name;

  return (
    <div>
      <PageHeader title="Smart Builder" victor={false}
                  description="Construisez la structure documentaire et les workflows par import de fichier, par prompts ou à la main. Rien ne part en production avant votre vérification." />
      {pilot && (
        <Card className="mb-5 flex flex-wrap items-center gap-3 p-4">
          <span className="text-sm font-medium">Organisation</span>
          <Select className="max-w-sm" value={tenantId ?? ""} onChange={(e) => navigate(`/platform/builder/${e.target.value}`)}>
            <option value="">Choisir une organisation…</option>
            {tenants.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
          </Select>
          {tenantName && <span className="text-xs text-muted-foreground">Vous préparez les changements de {tenantName} en tant que Pilote ; ils sont tracés dans son journal.</span>}
        </Card>
      )}
      {!base ? (
        <Card><EmptyState icon={Layers} title="Choisissez une organisation" description="Le builder du Pilote prépare la structure et les workflows d'une organisation." /></Card>
      ) : (
        <>
          <Tabs value={tab} onChange={setTab} items={[{ value: "structure", label: "Structure documentaire", icon: Boxes }, { value: "workflows", label: "Workflows", icon: GitBranch }]} />
          {tab === "structure" ? <StructureBuilder key={base} base={base} /> : <WorkflowBuilder key={base} base={base} pilot={pilot} />}
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------------------------- shared bits
function Notes({ notes }: { notes: string[] }) {
  if (!notes.length) return null;
  return (
    <Card className="p-4">
      <p className="mb-2 flex items-center gap-2 text-sm font-medium"><Sparkles className="size-4 text-primary" /> Ce qui a été compris</p>
      <ul className="space-y-1.5 text-sm text-muted-foreground">{notes.slice(-5).map((n, i) => <li key={i}>{n}</li>)}</ul>
    </Card>
  );
}

function HistoryList({ items }: { items: { at: string; by: string; action: string }[] }) {
  if (!items.length) return null;
  return (
    <details className="rounded-xl border bg-card p-4 text-sm">
      <summary className="flex cursor-pointer items-center gap-2 font-medium"><History className="size-4" /> Historique du brouillon ({items.length})</summary>
      <ul className="mt-3 space-y-1 text-xs text-muted-foreground">
        {[...items].reverse().map((h, i) => <li key={i}><span className="tabular-nums">{formatDate(h.at)}</span> · {h.by} · {h.action}</li>)}
      </ul>
    </details>
  );
}

function SecurityList({ recs, onFix, onAskAi, aiAvailable, aiBusy }: { recs: Rec[]; onFix?: (r: Rec) => void; onAskAi?: () => void; aiAvailable: boolean; aiBusy?: boolean }) {
  return (
    <Card>
      <CardHeader icon={ShieldAlert} title="Recommandations de sécurité"
                  description="Vérifications automatiques à chaque relecture ; l'IA peut en proposer d'autres, à titre de conseil."
                  actions={onAskAi && <Button size="sm" variant="outline" onClick={onAskAi} loading={aiBusy} disabled={!aiAvailable}
                                              title={aiAvailable ? undefined : "Aucun fournisseur d'IA configuré"}><Sparkles /> Avis de l'IA</Button>} />
      <div className="space-y-2 p-5 pt-0">
        {recs.length === 0 && <p className="flex items-center gap-2 text-sm text-emerald-700 dark:text-emerald-300"><ShieldCheck className="size-4" /> Aucune recommandation : rien à signaler.</p>}
        {recs.map((r) => (
          <div key={r.id} className="flex flex-wrap items-start gap-3 rounded-lg border p-3">
            <span className={cn("rounded-full px-2 py-0.5 text-[11px] font-medium", SEV[r.severity].cls)}>{SEV[r.severity].label}</span>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium">{r.title}{r.source === "ai" && <span className="ml-2 rounded bg-primary/10 px-1.5 text-[10px] text-primary">IA</span>}</p>
              <p className="mt-0.5 text-xs text-muted-foreground">{r.detail}</p>
            </div>
            {r.fix && onFix && <Button size="sm" variant="outline" onClick={() => onFix(r)}><Check /> Appliquer</Button>}
          </div>
        ))}
      </div>
    </Card>
  );
}

function ImportBox({ accept, hint, onFile, aiChoice, busy }: { accept: string; hint: string; onFile: (f: File, useAi: boolean, instructions: string) => void;
                                                              aiChoice?: boolean; busy: boolean }) {
  const ref = useRef<HTMLInputElement>(null);
  const [useAi, setUseAi] = useState(true);
  const [instructions, setInstructions] = useState("");
  const [over, setOver] = useState(false);
  return (
    <div className="space-y-3">
      <button type="button" onClick={() => ref.current?.click()} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
              onDrop={(e) => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files[0]; if (f) onFile(f, useAi, instructions); }}
              className={cn("flex w-full flex-col items-center gap-1.5 rounded-xl border-2 border-dashed p-6 text-center transition", over ? "border-primary bg-primary/5" : "border-border hover:border-primary/50")}>
        {busy ? <Spinner /> : <Upload className="size-6 text-muted-foreground" />}
        <span className="text-sm font-medium">{busy ? "Lecture du fichier…" : "Choisissez ou glissez un fichier"}</span>
        <span className="text-xs text-muted-foreground">{hint}</span>
      </button>
      <input ref={ref} type="file" accept={accept} className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) onFile(f, useAi, instructions); e.target.value = ""; }} />
      <Input value={instructions} onChange={(e) => setInstructions(e.target.value)} placeholder="Consignes facultatives (ex. « la feuille Achats décrit le circuit »)" />
      {aiChoice && <SwitchField checked={useAi} onChange={setUseAi} label="Faire comprendre le fichier par l'IA (sinon lecture par règles)" />}
    </div>
  );
}

function PromptBox({ placeholder, onSubmit, busy, disabled, label = "Construire" }: { placeholder: string; onSubmit: (t: string) => Promise<boolean | void>; busy: boolean;
                                                                                   disabled?: boolean; label?: string }) {
  const [text, setText] = useState("");
  return (
    <div className="space-y-2">
      <Textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} placeholder={placeholder} disabled={disabled} />
      <div className="flex items-center justify-between gap-2">
        {disabled ? <span className="text-xs text-muted-foreground">Aucun fournisseur d'IA configuré : utilisez l'import ou l'édition à la main.</span> : <span />}
        <Button size="sm" loading={busy} disabled={disabled || !text.trim()} onClick={async () => { if ((await onSubmit(text.trim())) !== false) setText(""); }}><Wand2 /> {label}</Button>
      </div>
    </div>
  );
}

function PublishBox({ disabled, busy, onPublish, label, blockers }: { disabled: boolean; busy: boolean; onPublish: () => void; label: string; blockers: number }) {
  const [ok, setOk] = useState(false);
  return (
    <Card className="p-5">
      <p className="mb-3 flex items-center gap-2 font-medium"><Rocket className="size-4 text-primary" /> Mise en production</p>
      {blockers > 0 && <p className="mb-3 flex items-center gap-2 text-sm text-red-700 dark:text-red-300"><CircleAlert className="size-4" /> {blockers} erreur(s) à corriger avant de publier.</p>}
      <label className="mb-4 flex items-start gap-2 text-sm"><input type="checkbox" className="mt-0.5" checked={ok} onChange={(e) => setOk(e.target.checked)} />
        J'ai relu les changements et les recommandations : je publie en connaissance de cause.</label>
      <Button onClick={onPublish} loading={busy} disabled={disabled || !ok || blockers > 0}><Rocket /> {label}</Button>
    </Card>
  );
}

// ---------------------------------------------------------------------------------------------- structure
function StructureBuilder({ base }: { base: string }) {
  const qc = useQueryClient();
  const key = ["builder", base, "structure"];
  const { data, isLoading } = useQuery({ queryKey: key, queryFn: () => api<StructState>(`${base}/structure`) });
  const [local, setLocal] = useState<Draft | null>(null);
  const [dirty, setDirty] = useState(false);
  const [step, setStep] = useState<"build" | "review">("build");
  const [busy, setBusy] = useState<string | null>(null);
  const [aiRecs, setAiRecs] = useState<Rec[]>([]);
  const [sel, setSel] = useState<{ kind: "document_types" | "object_types" | "folders"; code?: string } | null>(null);
  useEffect(() => { if (data && !dirty) setLocal(data.draft); }, [data, dirty]);

  const apply = (r: StructState) => { qc.setQueryData(key, r); setLocal(r.draft); setDirty(false); };
  const run = async (label: string, fn: () => Promise<StructState>, ok?: string) => {
    setBusy(label);
    try { const r = await fn(); apply(r); if (ok) toast.success(ok); return r; } catch (e) { toast.error((e as Error).message); return null; } finally { setBusy(null); }
  };
  const save = () => local && run("save", () => api<StructState>(`${base}/structure`, { method: "PUT", body: local }), "Brouillon enregistré");
  const edit = (fn: (d: Draft) => void) => setLocal((cur) => { if (!cur) return cur; const d = structuredClone(cur); fn(d); setDirty(true); return d; });
  const review = data?.review;

  const upload = (f: File, useAi: boolean, instructions: string) => {
    const fd = new FormData(); fd.append("file", f); fd.append("use_ai", String(useAi)); fd.append("instructions", instructions);
    void run("import", () => api<StructState>(`${base}/structure/import`, { method: "POST", body: fd }), `Fichier « ${f.name} » lu`)
      .then((r) => r?.import && toast.message(r.import.used_ai ? "Structure déduite par l'IA" : "Lecture par règles : vérifiez les types de champs"));
  };
  const prompt = async (text: string) => {
    if (dirty) await save();
    return !!(await run("prompt", () => api<StructState>(`${base}/structure/prompt`, { method: "POST", body: { request: text } }), "Brouillon mis à jour par l'IA"));
  };
  const fix = (r: Rec) => edit((d) => {
    const f = r.fix as { op: string; type?: string; object?: string; field?: string };
    const list = f.object ? d.object_types : d.document_types;
    const ent = list.find((e) => e.code === (f.object ?? f.type));
    if (!ent) return;
    if (f.op === "set_sensitive") { const fld = ent.fields.find((x) => x.technical_name === f.field); if (fld) fld.sensitive = true; }
    if (f.op === "set_protect") ent.protect = true;
    if (f.op === "set_validation") ent.requires_validation = true;
  });
  const goReview = async () => { if (dirty) await save(); setStep("review"); };
  const publish = async () => {
    setBusy("publish");
    try {
      const r = await api<{ stats: Record<string, number> }>(`${base}/structure/publish`, { method: "POST", body: { confirm: true, expected_updated_at: data?.draft?.updated_at } });
      toast.success(`Structure publiée : ${r.stats.created} créé(s), ${r.stats.updated} mis à jour, ${r.stats.deactivated} désactivé(s), ${r.stats.folders} dossier(s)`);
      setStep("build"); setAiRecs([]);
      qc.invalidateQueries({ queryKey: key }); qc.invalidateQueries({ queryKey: ["document-types"] });
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  const askAi = async () => {
    setBusy("ai-sec");
    try { if (dirty) await save(); setAiRecs(await api<Rec[]>(`${base}/structure/security-ai`, { method: "POST" })); } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };

  if (isLoading || !data) return <Card className="p-10 text-center"><Spinner /></Card>;
  if (!local) {
    return (
      <div className="grid gap-5 lg:grid-cols-3">
        <Card className="p-5 lg:col-span-1">
          <p className="mb-3 font-medium">Démarrer un brouillon</p>
          <div className="space-y-2">
            <ChoiceCard type="radio" checked={false} onChange={() => run("start", () => api(`${base}/structure/start`, { method: "POST", body: { origin: "current" } }))}
                        icon={Layers} title="Partir de la structure actuelle" description="Pour ajuster ou réorganiser ce qui existe." />
            <ChoiceCard type="radio" checked={false} onChange={() => run("start", () => api(`${base}/structure/start`, { method: "POST", body: { origin: "empty" } }))}
                        icon={Plus} title="Partir de zéro" description="Le brouillon s'ajoute à l'existant, sans rien retirer." />
            {data.previous && <ChoiceCard type="radio" checked={false} onChange={() => run("start", () => api(`${base}/structure/start`, { method: "POST", body: { origin: "previous" } }))}
                                          icon={RotateCcw} title="Restaurer la structure précédente" description={`Enregistrée avant la publication du ${formatDate(data.previous.at)}.`} />}
          </div>
        </Card>
        <Card className="p-5"><p className="mb-3 flex items-center gap-2 font-medium"><FileSpreadsheet className="size-4 text-primary" /> Importer un Excel</p>
          <ImportBox accept=".xlsx,.xlsm,.csv" hint="Liste de champs par type, ou feuilles de données (chaque colonne devient un champ)" onFile={upload} aiChoice={data.ai} busy={busy === "import"} /></Card>
        <Card className="p-5"><p className="mb-3 flex items-center gap-2 font-medium"><Wand2 className="size-4 text-primary" /> Décrire à l'IA</p>
          <PromptBox placeholder="Ex. « Cabinet comptable : factures clients et fournisseurs, relevés bancaires, liasses fiscales, avec un référentiel Clients »" onSubmit={prompt} busy={busy === "prompt"} disabled={!data.ai} /></Card>
      </div>
    );
  }

  const entities = (k: "document_types" | "object_types") => local[k];
  const current = sel && sel.kind !== "folders" ? local[sel.kind].find((e) => e.code === sel.code) : undefined;
  const errorsCount = review?.errors.length ?? 0;
  return (
    <div className="space-y-5">
      <Card className="flex flex-wrap items-center gap-3 p-4">
        <Badge>Brouillon</Badge>
        <span className="text-sm text-muted-foreground">
          {local.source.label ? `Source : ${local.source.label}` : "Brouillon"}{local.updated_at ? ` · modifié le ${formatDate(local.updated_at)} par ${local.updated_by}` : ""}
        </span>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <Select className="h-8 w-auto text-xs" value={local.mode} onChange={(e) => edit((d) => { d.mode = e.target.value as Draft["mode"]; })}>
            <option value="additive">S'ajoute à la structure (rien n'est retiré)</option>
            <option value="complete">Remplace toute la structure</option>
          </Select>
          {dirty && <Button size="sm" onClick={save} loading={busy === "save"}>Enregistrer le brouillon</Button>}
          <Button size="sm" variant="outline" onClick={async () => { if (await confirm("Repartir de zéro ?", { description: "Le brouillon actuel est remplacé par un brouillon vide." }))
            void run("start", () => api(`${base}/structure/start`, { method: "POST", body: { origin: "empty" } })); }}><RotateCcw /> Recommencer</Button>
          <Button size="sm" variant="ghost" onClick={async () => { if (await confirm("Abandonner le brouillon ?", { destructive: true, description: "Rien n'a été publié ; le brouillon est supprimé." }))
            void run("discard", () => api(`${base}/structure`, { method: "DELETE" }), "Brouillon abandonné"); }}><Trash2 /> Abandonner</Button>
        </div>
      </Card>

      <Tabs value={step} onChange={(v) => (v === "review" ? void goReview() : setStep("build"))}
            items={[{ value: "build", label: "1. Construire", icon: PenLine }, { value: "review", label: "2. Vérifier et publier", icon: ShieldCheck, count: errorsCount || undefined }]} />

      {step === "build" ? (
        <div className="grid gap-5 xl:grid-cols-[300px_minmax(0,1fr)_320px]">
          <Card className="h-fit p-3">
            {(["document_types", "object_types"] as const).map((k) => (
              <div key={k} className="mb-3">
                <div className="flex items-center justify-between px-2 py-1">
                  <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{k === "document_types" ? "Types de documents" : "Référentiels"} ({entities(k).length})</span>
                  <Button size="sm" variant="ghost" aria-label="Ajouter" onClick={() => { const name = k === "document_types" ? "Nouveau type" : "Nouveau référentiel"; let code = slug(name), i = 2;
                    while (local[k].some((e) => e.code === code)) code = `${slug(name)}_${i++}`;
                    edit((d) => { d[k].push({ code, name, description: null, fields: [], ...(k === "document_types" ? { requires_validation: false, protect: false } : {}) }); }); setSel({ kind: k, code }); }}><Plus /></Button>
                </div>
                {entities(k).map((e) => (
                  <button key={e.code} type="button" onClick={() => setSel({ kind: k, code: e.code })}
                          className={cn("flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm", sel?.code === e.code && sel.kind === k ? "bg-primary/10 text-primary" : "hover:bg-muted")}>
                    <span className="min-w-0 flex-1 truncate">{e.name}</span>
                    {e.protect && <Lock className="size-3.5 text-muted-foreground" />}
                    <span className="text-xs tabular-nums text-muted-foreground">{e.fields.length}</span>
                  </button>
                ))}
              </div>
            ))}
            <button type="button" onClick={() => setSel({ kind: "folders" })}
                    className={cn("flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm", sel?.kind === "folders" ? "bg-primary/10 text-primary" : "hover:bg-muted")}>
              <FolderTree className="size-4" /> Dossiers ({local.folders.length})
            </button>
          </Card>

          <div className="min-w-0">
            {sel?.kind === "folders" ? (
              <Card className="p-5">
                <p className="mb-1 font-medium">Arborescence des dossiers</p>
                <p className="mb-3 text-xs text-muted-foreground">Un chemin par ligne, avec « / » entre les niveaux. Les dossiers ne sont jamais supprimés par le builder.</p>
                <Textarea rows={14} value={local.folders.join("\n")} onChange={(e) => edit((d) => { d.folders = e.target.value.split("\n").map((x) => x.trim()).filter(Boolean); })}
                          placeholder={"Comptabilité/Factures fournisseurs\nComptabilité/Factures clients\nRH/Contrats"} />
              </Card>
            ) : current && sel ? (
              <EntityEditor key={`${sel.kind}:${current.code}`} entity={current} isDoc={sel.kind === "document_types"} kinds={data.kinds}
                            objects={local.object_types.map((o) => ({ code: o.code, name: o.name }))}
                            onChange={(ent) => edit((d) => { const list = d[sel.kind as "document_types"]; const i = list.findIndex((e) => e.code === current.code); list[i] = ent; })}
                            onCodeChange={(code) => setSel({ kind: sel.kind, code })}
                            onDelete={() => { edit((d) => { d[sel.kind as "document_types"] = d[sel.kind as "document_types"].filter((e) => e.code !== current.code); }); setSel(null); }} />
            ) : (
              <Card className="p-5">
                <p className="mb-2 font-medium">Votre brouillon</p>
                <p className="text-sm text-muted-foreground">{local.document_types.length} type(s) de documents, {local.object_types.length} référentiel(s), {local.folders.length} dossier(s).
                  Sélectionnez un élément à gauche pour le modifier, ou complétez le brouillon par import ou par prompt.</p>
              </Card>
            )}
          </div>

          <div className="space-y-5">
            <Card className="p-4"><p className="mb-3 flex items-center gap-2 text-sm font-medium"><Wand2 className="size-4 text-primary" /> Modifier par prompt</p>
              <PromptBox placeholder="Ex. « Ajoute un champ IBAN au référentiel Fournisseur » ou « Renomme Facture en Facture fournisseur »" onSubmit={prompt}
                         busy={busy === "prompt"} disabled={!data.ai} label="Appliquer" /></Card>
            <Card className="p-4"><p className="mb-3 flex items-center gap-2 text-sm font-medium"><FileSpreadsheet className="size-4 text-primary" /> Compléter par un Excel</p>
              <ImportBox accept=".xlsx,.xlsm,.csv" hint="Les types de même code sont remplacés, les autres ajoutés" onFile={upload} aiChoice={data.ai} busy={busy === "import"} /></Card>
            <Notes notes={local.notes} />
            <HistoryList items={local.history} />
          </div>
        </div>
      ) : review ? (
        <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_380px]">
          <div className="space-y-5">
            {(review.errors.length > 0 || review.warnings.length > 0) && (
              <Card className="p-5">
                {review.errors.map((e, i) => <p key={`e${i}`} className="flex gap-2 text-sm text-red-700 dark:text-red-300"><CircleAlert className="mt-0.5 size-4 shrink-0" /><span><b>{e.path}</b> — {e.message}</span></p>)}
                {review.warnings.map((w, i) => <p key={`w${i}`} className="mt-1 flex gap-2 text-sm text-amber-700 dark:text-amber-300"><AlertTriangle className="mt-0.5 size-4 shrink-0" /><span><b>{w.path}</b> — {w.message}</span></p>)}
              </Card>
            )}
            <Card>
              <CardHeader icon={Layers} title="Ce qui va changer en production"
                          description={`${review.summary.add ?? 0} ajout(s), ${review.summary.update ?? 0} modification(s), ${review.summary.deactivate ?? 0} désactivation(s)`} />
              <div className="divide-y p-5 pt-0">
                {review.changes.length === 0 && <p className="py-3 text-sm text-muted-foreground">Aucun changement : le brouillon correspond à la production.</p>}
                {review.changes.map((c, i) => (
                  <div key={i} className="flex flex-wrap items-start gap-3 py-3">
                    <span className={cn("rounded-full px-2 py-0.5 text-[11px] font-medium", ACTION[c.action as keyof typeof ACTION]?.cls)}>{ACTION[c.action as keyof typeof ACTION]?.label ?? c.action}</span>
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-medium">{c.label} <span className="font-normal text-muted-foreground">· {ENTITY[c.entity as keyof typeof ENTITY] ?? c.entity}</span></p>
                      {c.details.length > 0 && <ul className="mt-1 list-disc pl-4 text-xs text-muted-foreground">{c.details.map((d, j) => <li key={j}>{d}</li>)}</ul>}
                    </div>
                  </div>
                ))}
              </div>
            </Card>
            <SecurityList recs={[...review.security, ...aiRecs]} onFix={(r) => { fix(r); toast.message("Correction appliquée au brouillon : enregistrez puis relisez"); setStep("build"); }}
                          onAskAi={askAi} aiAvailable={data.ai} aiBusy={busy === "ai-sec"} />
          </div>
          <div className="space-y-5">
            <PublishBox disabled={dirty} busy={busy === "publish"} onPublish={publish} label="Publier la structure" blockers={errorsCount} />
            <Card className="p-4 text-xs text-muted-foreground">
              Avant la publication, la structure en production est enregistrée : vous pourrez la recharger dans un brouillon (« Restaurer la structure précédente »).
              Un champ qui contient déjà des valeurs n'est jamais supprimé ; un type retiré est désactivé, ses documents sont conservés.
            </Card>
          </div>
        </div>
      ) : null}
    </div>
  );
}

function EntityEditor({ entity, isDoc, kinds, objects, onChange, onDelete, onCodeChange }: {
  entity: Entity; isDoc: boolean; kinds: { value: string; label: string }[]; objects: { code: string; name: string }[];
  onChange: (e: Entity) => void; onDelete: () => void; onCodeChange: (code: string) => void;
}) {
  const set = (patch: Partial<Entity>) => onChange({ ...entity, ...patch });
  const setField = (i: number, patch: Partial<FieldDef>) => set({ fields: entity.fields.map((f, j) => (j === i ? { ...f, ...patch } : f)) });
  const move = (i: number, d: -1 | 1) => { const f = [...entity.fields]; const [x] = f.splice(i, 1); f.splice(i + d, 0, x); set({ fields: f }); };
  return (
    <Card className="p-5">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Nom"><Input value={entity.name} onChange={(e) => set({ name: e.target.value })} /></Field>
        <Field label="Code technique" hint="Lettres minuscules, chiffres et _"><Input value={entity.code} onChange={(e) => { const code = slug(e.target.value); set({ code }); onCodeChange(code); }} /></Field>
        <Field label="Description" className="sm:col-span-2"><Input value={entity.description ?? ""} onChange={(e) => set({ description: e.target.value || null })} /></Field>
        {isDoc && <Field label="Indices de reconnaissance pour l'IA" className="sm:col-span-2"><Input value={entity.classification_hints ?? ""} placeholder="Mots, mentions ou mise en page qui reconnaissent ce type"
                                                                                                    onChange={(e) => set({ classification_hints: e.target.value || null })} /></Field>}
      </div>
      {isDoc && (
        <div className="mt-3 flex flex-wrap gap-x-6 gap-y-2">
          <SwitchField checked={!!entity.requires_validation} onChange={(v) => set({ requires_validation: v })} label="Validation humaine des valeurs extraites" />
          <SwitchField checked={!!entity.protect} onChange={(v) => set({ protect: v })} label="Protéger les copies (anti-OCR + empreinte)" />
        </div>
      )}
      <div className="mt-5 flex items-center justify-between">
        <p className="text-sm font-medium">Champs ({entity.fields.length})</p>
        <Button size="sm" variant="outline" onClick={() => set({ fields: [...entity.fields, { technical_name: `champ_${entity.fields.length + 1}`, display_name: "Nouveau champ", data_type: "text",
                                                                                              required: false, allowed_values: null, description: null, sensitive: false, object_type_code: null }] })}><Plus /> Champ</Button>
      </div>
      <div className="mt-2 space-y-2">
        {entity.fields.map((f, i) => (
          <div key={i} className="rounded-lg border p-3">
            <div className="grid gap-2 md:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)_auto]">
              <Input value={f.display_name} aria-label="Libellé" onChange={(e) => setField(i, { display_name: e.target.value, technical_name: slug(e.target.value) })} />
              <Select value={f.data_type} aria-label="Type de champ" onChange={(e) => setField(i, { data_type: e.target.value })}>
                {kinds.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
              </Select>
              <div className="flex items-center gap-1">
                <Button size="sm" variant="ghost" aria-label="Monter" disabled={i === 0} onClick={() => move(i, -1)}><ArrowUp /></Button>
                <Button size="sm" variant="ghost" aria-label="Descendre" disabled={i === entity.fields.length - 1} onClick={() => move(i, 1)}><ArrowDown /></Button>
                <Button size="sm" variant="ghost" aria-label="Supprimer le champ" onClick={() => set({ fields: entity.fields.filter((_, j) => j !== i) })}><X /></Button>
              </div>
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-x-5 gap-y-2 text-xs">
              <span className="text-muted-foreground">{f.technical_name}</span>
              <label className="flex items-center gap-1.5"><input type="checkbox" checked={f.required} onChange={(e) => setField(i, { required: e.target.checked })} /> Obligatoire</label>
              <label className="flex items-center gap-1.5"><input type="checkbox" checked={f.sensitive} onChange={(e) => setField(i, { sensitive: e.target.checked })} /> Sensible</label>
              {(f.data_type === "dropdown" || f.data_type === "multi_select") && (
                <Input className="h-8 min-w-[16rem] flex-1 text-xs" placeholder="Valeurs séparées par des points-virgules" value={(f.allowed_values ?? []).join("; ")}
                       onChange={(e) => setField(i, { allowed_values: e.target.value.split(";").map((x) => x.trim()).filter(Boolean) })} />
              )}
              {f.data_type === "reference" && (
                <Select className="h-8 w-auto text-xs" value={f.object_type_code ?? ""} onChange={(e) => setField(i, { object_type_code: e.target.value || null })}>
                  <option value="">Référentiel visé…</option>
                  {objects.map((o) => <option key={o.code} value={o.code}>{o.name}</option>)}
                </Select>
              )}
            </div>
          </div>
        ))}
      </div>
      <div className="mt-5 flex justify-end"><Button variant="ghost" onClick={onDelete}><Trash2 /> Retirer du brouillon</Button></div>
    </Card>
  );
}

// ---------------------------------------------------------------------------------------------- workflows
function WorkflowBuilder({ base, pilot }: { base: string; pilot: boolean }) {
  const qc = useQueryClient();
  const key = ["builder", base, "workflows"];
  const { data, isLoading } = useQuery({ queryKey: key, queryFn: () => api<WfStateResp>(`${base}/workflows`) });
  const { data: types = [] } = useDocumentTypes();
  const { data: live = [] } = useQuery({ queryKey: ["workflow-defs"], enabled: !pilot,
                                         queryFn: () => api<{ id: string; name: string; kind: string }[]>("/workflows/definitions") });
  const [busy, setBusy] = useState<string | null>(null);
  const [design, setDesign] = useState<{ index: number | null; def: SMDefinition } | null>(null);
  const [promptFor, setPromptFor] = useState<number | null>(null);
  const [aiRecs, setAiRecs] = useState<Rec[]>([]);
  const [step, setStep] = useState<"build" | "review">("build");
  const run = async (label: string, fn: () => Promise<WfStateResp>, ok?: string) => {
    setBusy(label);
    try { const r = await fn(); qc.setQueryData(key, r); if (ok) toast.success(ok); return r; } catch (e) { toast.error((e as Error).message); return null; } finally { setBusy(null); }
  };
  const draft = data?.draft;
  const typeId = (code: string | null) => types.find((t) => t.code === code)?.id ?? null;
  const typeCode = (id: string | null) => types.find((t) => t.id === id)?.code ?? null;
  const toSM = (w: Wf): SMDefinition => ({ name: w.name, description: w.description, is_active: true, kind: "state_machine", reject_document: true,
                                           trigger: { mode: w.trigger_mode, document_type_id: typeId(w.document_type_code), conditions: [] },
                                           states: w.states as SMDefinition["states"], transitions: w.transitions as unknown as SMDefinition["transitions"] });
  const fromSM = (d: SMDefinition, ref: string | null): Wf => ({ ref_id: ref, name: d.name, description: d.description, document_type_code: typeCode(d.trigger.document_type_id),
                                                                trigger_mode: d.trigger.mode, states: d.states as unknown as WfState[], transitions: d.transitions as unknown as WfTrans[] });
  const putDraft = (workflows: Wf[], ok?: string) => run("save", () => api<WfStateResp>(`${base}/workflows`, { method: "PUT", body: { ...(draft ?? {}), workflows } }), ok);
  const upload = (f: File, _ai: boolean, instructions: string) => {
    const fd = new FormData(); fd.append("file", f); fd.append("instructions", instructions);
    void run("import", () => api<WfStateResp>(`${base}/workflows/import`, { method: "POST", body: fd }), `Fichier « ${f.name} » compris`);
  };
  const prompt = async (text: string) => !!(await run("prompt", () => api<WfStateResp>(`${base}/workflows/prompt`, { method: "POST", body: { request: text, index: promptFor } }),
                                                       promptFor === null ? "Workflow ajouté au brouillon" : "Workflow modifié"));
  const fix = (r: Rec) => {
    if (!draft) return;
    const f = r.fix as { op: string; workflow: number; transition: string };
    const wfs = structuredClone(draft.workflows);
    const t = wfs[f.workflow]?.transitions.find((x) => x.key === f.transition);
    if (f.op === "require_comment" && t) t.require_comment = true;
    void putDraft(wfs, "Correction appliquée");
  };
  const publish = async () => {
    setBusy("publish");
    try {
      const r = await api<{ published: { name: string; action: string; version: number }[] }>(`${base}/workflows/publish`, { method: "POST", body: { confirm: true, expected_updated_at: draft?.updated_at } });
      toast.success(`${r.published.length} workflow(s) publié(s)`);
      setStep("build"); setAiRecs([]);
      qc.invalidateQueries({ queryKey: key }); qc.invalidateQueries({ queryKey: ["workflow-defs"] });
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  const recs = useMemo(() => [...(data?.review?.workflows.flatMap((w) => w.security) ?? []), ...aiRecs], [data, aiRecs]);
  if (isLoading || !data) return <Card className="p-10 text-center"><Spinner /></Card>;
  const machines = live.filter((d) => d.kind === "state_machine");
  const errors = data.review?.errors ?? 0;

  return (
    <div className="space-y-5">
      {draft && draft.workflows.length > 0 && (
        <Tabs value={step} onChange={setStep} items={[{ value: "build", label: "1. Construire", icon: PenLine }, { value: "review", label: "2. Vérifier et publier", icon: ShieldCheck, count: errors || undefined }]} />
      )}
      {step === "build" || !draft?.workflows.length ? (
        <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_340px]">
          <div className="space-y-4">
            {!draft?.workflows.length && (
              <Card><EmptyState icon={GitBranch} title="Aucun workflow dans le brouillon" description="Décrivez un circuit à l'IA, importez un fichier (Excel, BPMN, procédure Word ou PDF) ou dessinez-le." /></Card>
            )}
            {draft?.workflows.map((w, i) => {
              const rv = data.review?.workflows[i];
              return (
                <Card key={i} className="p-5">
                  <div className="flex flex-wrap items-start gap-3">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="font-semibold">{w.name}</h3>
                        <span className={cn("rounded-full px-2 py-0.5 text-[11px] font-medium", ACTION[rv?.action ?? "add"].cls)}>{rv?.action === "update" ? `Nouvelle version (v${rv.version})` : "Nouveau"}</span>
                        {rv && rv.errors.length > 0 && <Badge className="bg-red-500/10 text-red-700">{rv.errors.length} erreur(s)</Badge>}
                      </div>
                      <p className="mt-1 text-xs text-muted-foreground">{w.states.length} états · {w.transitions.length} transitions{w.document_type_code ? ` · type ${w.document_type_code}` : ""}</p>
                      <div className="mt-3 flex flex-wrap items-center gap-1.5">
                        {w.states.map((s) => <span key={s.key} className="rounded-md px-2 py-0.5 text-xs text-white" style={{ background: s.color }}>{s.name}</span>)}
                      </div>
                      {rv?.errors.map((e, j) => <p key={j} className="mt-2 flex gap-2 text-xs text-red-700 dark:text-red-300"><CircleAlert className="size-3.5 shrink-0" /> {e}</p>)}
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      <Button size="sm" variant="outline" onClick={() => setDesign({ index: i, def: toSM(w) })}><PenLine /> Dessiner</Button>
                      <Button size="sm" variant="outline" disabled={!data.ai} onClick={() => setPromptFor(i)}><Wand2 /> Prompt</Button>
                      <Button size="sm" variant="ghost" aria-label="Retirer du brouillon" onClick={() => void putDraft(draft.workflows.filter((_, j) => j !== i), "Workflow retiré du brouillon")}><Trash2 /></Button>
                    </div>
                  </div>
                </Card>
              );
            })}
            {draft && <Notes notes={draft.notes} />}
            {draft && <HistoryList items={draft.history} />}
            {draft && draft.workflows.length > 0 && <div className="flex justify-end">
              <Button variant="ghost" onClick={async () => { if (await confirm("Abandonner le brouillon de workflows ?", { destructive: true }))
                void run("discard", () => api(`${base}/workflows`, { method: "DELETE" }), "Brouillon abandonné"); }}><Trash2 /> Abandonner le brouillon</Button></div>}
          </div>
          <div className="space-y-5">
            <Card className="p-4">
              <p className="mb-3 flex items-center gap-2 text-sm font-medium"><Wand2 className="size-4 text-primary" />
                {promptFor === null ? "Décrire un workflow à l'IA" : `Modifier « ${draft?.workflows[promptFor]?.name} » par prompt`}</p>
              {promptFor !== null && <button type="button" className="mb-2 text-xs text-primary" onClick={() => setPromptFor(null)}>← Nouveau workflow plutôt</button>}
              <PromptBox placeholder={promptFor === null ? "Ex. « Facture fournisseur : réception, contrôle par la comptabilité, validation du manager au-delà de 5 000 €, paiement »"
                                                         : "Ex. « Ajoute une étape de validation DAF avant le paiement »"} onSubmit={prompt} busy={busy === "prompt"} disabled={!data.ai} />
            </Card>
            <Card className="p-4"><p className="mb-3 flex items-center gap-2 text-sm font-medium"><Upload className="size-4 text-primary" /> Importer un fichier</p>
              <ImportBox accept=".xlsx,.xlsm,.csv,.bpmn,.xml,.docx,.pdf,.txt,.md" hint="Tableau d'étapes, diagramme BPMN, ou procédure rédigée (Word, PDF, texte — IA requise)"
                         onFile={upload} busy={busy === "import"} /></Card>
            <Card className="space-y-2 p-4">
              <p className="text-sm font-medium">À la main</p>
              <Button size="sm" variant="outline" className="w-full" onClick={() => setDesign({ index: null, def: {
                name: "Nouveau workflow", description: null, is_active: true, kind: "state_machine", reject_document: true, trigger: { mode: "manual", document_type_id: null, conditions: [] },
                states: [
                  { key: "brouillon", name: "Brouillon", color: "#64748b", initial: true, final: false, outcome: null, document_status: null, on_hold: false, x: 40, y: 160, mail_template: null },
                  { key: "valide", name: "Validé", color: "#22c55e", initial: false, final: true, outcome: "approved", document_status: "published", on_hold: false, x: 340, y: 60, mail_template: null },
                  { key: "refuse", name: "Refusé", color: "#ef4444", initial: false, final: true, outcome: "rejected", document_status: "rejected", on_hold: false, x: 340, y: 260, mail_template: null }],
                transitions: [
                  { key: "valider", name: "Valider", from: "brouillon", to: "valide", allowed: [], notify: [], conditions: [], require_comment: false },
                  { key: "refuser", name: "Refuser", from: "brouillon", to: "refuse", allowed: [], notify: [], conditions: [], require_comment: true }] } })}><Plus /> Dessiner un workflow</Button>
              {!pilot && machines.length > 0 && (
                <Select value="" onChange={(e) => e.target.value && void run("start", () => api<WfStateResp>(`${base}/workflows/start`, { method: "POST", body: { workflow_id: e.target.value } }),
                                                                                    "Workflow ajouté au brouillon pour modification")}>
                  <option value="">Modifier un workflow existant…</option>
                  {machines.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                </Select>
              )}
              {pilot && <p className="text-xs text-muted-foreground">En mode Pilote, les rôles et types de l'organisation se désignent par leur code dans les prompts ou les fichiers.</p>}
            </Card>
          </div>
        </div>
      ) : (
        <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_380px]">
          <div className="space-y-5">
            {data.review?.workflows.map((w) => (
              <Card key={w.index} className="p-5">
                <p className="font-medium">{w.name} <span className={cn("ml-2 rounded-full px-2 py-0.5 text-[11px]", ACTION[w.action].cls)}>{w.action === "update" ? `version ${w.version}` : "nouveau"}</span></p>
                {w.errors.map((e, j) => <p key={j} className="mt-2 flex gap-2 text-sm text-red-700 dark:text-red-300"><CircleAlert className="size-4 shrink-0" /> {e}</p>)}
                {w.changes.length > 0 && <ul className="mt-2 list-disc pl-5 text-sm text-muted-foreground">{w.changes.map((c, j) => <li key={j}>{c}</li>)}</ul>}
                {w.action === "add" && w.errors.length === 0 && <p className="mt-2 text-sm text-muted-foreground">Sera créé tel que dessiné.</p>}
              </Card>
            ))}
            <SecurityList recs={recs} onFix={fix} aiAvailable={data.ai} aiBusy={busy === "ai-sec"}
                          onAskAi={async () => { setBusy("ai-sec"); try { setAiRecs(await api<Rec[]>(`${base}/workflows/security-ai`, { method: "POST" })); }
                                                 catch (e) { toast.error((e as Error).message); } finally { setBusy(null); } }} />
          </div>
          <PublishBox disabled={false} busy={busy === "publish"} onPublish={publish} label="Publier les workflows" blockers={errors} />
        </div>
      )}

      {design && (
        <StateMachineDesigner initial={design.def} onClose={() => setDesign(null)} onSaved={() => setDesign(null)} applyLabel="Mettre dans le brouillon"
                              onApply={async (d) => {
                                const wfs = structuredClone(draft?.workflows ?? []);
                                if (design.index === null) wfs.push(fromSM(d, null)); else wfs[design.index] = fromSM(d, wfs[design.index].ref_id);
                                if (await putDraft(wfs, "Brouillon mis à jour")) setDesign(null);
                              }} />
      )}
    </div>
  );
}
