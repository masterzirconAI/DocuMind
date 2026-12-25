import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Eye, FileSearch, Fingerprint, LayoutTemplate, ShieldCheck, Sparkles, Trash2, Upload } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { act } from "@/lib/act";
import { useDocumentTypes } from "@/hooks/queries";
import { cn, formatDate } from "@/utils/format";
import { Badge, Button, Card, CardHeader, ChoiceCard, Field, Input, PageHeader, Select, SwitchField, Tabs } from "@/components/ui/primitives";

type Template = { source: string; name: string; primary: string; accent: string; font: string; header: string; show_logo: boolean; show_metadata: boolean;
                  footer: string; has_letterhead?: boolean; letterhead_name?: string; palette_from_logo?: string[] };
type DueRule = { field: string | null; offset_days: number | null; remind_days: number[]; notify: string; tag_overdue: boolean };
type Protection = { anti_ocr: boolean; fingerprint: boolean; level: "light" | "strong"; watermark: string };
type Upcoming = { document_id: string; title: string; type: string | null; due: string; days_left: number; overdue: boolean };
type Trace = { found: boolean; known?: boolean; fingerprint?: string; at?: string; action?: string; user?: { name: string; email: string } | null; actor?: string; document?: { id: string; title: string } | null; ip?: string | null };
type Tab = "template" | "due" | "protection";

export default function DocumentPoliciesPage() {
  const qc = useQueryClient();
  const { data: types = [] } = useDocumentTypes();
  const [typeId, setTypeId] = useState<string>("");
  const [tab, setTab] = useState<Tab>("template");
  useEffect(() => { if (!typeId && types[0]) setTypeId(types[0].id); }, [types, typeId]);
  const type = types.find((t) => t.id === typeId);
  const { data: saved = {} } = useQuery({ queryKey: ["templates"], queryFn: () => api<Record<string, Template | null>>("/templates") });
  const { data: dues = {} } = useQuery({ queryKey: ["due-rules"], queryFn: () => api<Record<string, DueRule>>("/due-dates/rules") });
  const { data: prot = {} } = useQuery({ queryKey: ["protection"], queryFn: () => api<Record<string, Protection>>("/protection/types") });
  const { data: upcoming = [] } = useQuery({ queryKey: ["due-upcoming"], queryFn: () => api<Upcoming[]>("/due-dates/upcoming", { query: { days: 30 } }) });

  return (
    <div className="space-y-5">
      <PageHeader title="Modèles, échéances & protection" description="Par type de document : la mise en page des documents rédigés, les dates d'échéance et leurs rappels, la protection des copies diffusées." />
      <div className="grid gap-5 lg:grid-cols-[260px_1fr]">
        <Card className="h-fit p-2">
          {types.map((t) => (
            <button key={t.id} onClick={() => setTypeId(t.id)} className={cn("flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm hover:bg-muted", typeId === t.id && "bg-muted font-medium")}>
              <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: t.color ?? "#94a3b8" }} />
              <span className="min-w-0 flex-1 truncate">{t.name}</span>
              {saved[t.id] && <LayoutTemplate className="h-3.5 w-3.5 text-muted-foreground" aria-label="Modèle" />}
              {dues[t.id] && <CalendarClock className="h-3.5 w-3.5 text-muted-foreground" aria-label="Échéance" />}
              {prot[t.id] && <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" aria-label="Protégé" />}
            </button>))}
        </Card>
        <div className="min-w-0">
          <Tabs value={tab} onChange={setTab} items={[{ value: "template", label: "Modèle", icon: LayoutTemplate }, { value: "due", label: "Échéance", icon: CalendarClock }, { value: "protection", label: "Protection", icon: ShieldCheck }]} />
          {type && tab === "template" && <TemplateEditor key={type.id} typeId={type.id} onSaved={() => qc.invalidateQueries({ queryKey: ["templates"] })} />}
          {type && tab === "due" && <DueEditor key={type.id} typeId={type.id} fields={type.fields.filter((f) => f.data_type === "date" || f.data_type === "datetime").map((f) => ({ value: f.technical_name, label: f.display_name }))} rule={dues[type.id]} />}
          {type && tab === "protection" && <ProtectionEditor key={type.id} typeId={type.id} rule={prot[type.id]} />}
        </div>
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader title="Échéances des 30 prochains jours" description="Documents dont la date d'échéance approche ou est dépassée." />
          <ul className="divide-y text-sm">
            {upcoming.slice(0, 12).map((u) => (
              <li key={u.document_id} className="flex items-center gap-3 px-5 py-2">
                <Link to={`/documents/${u.document_id}`} className="min-w-0 flex-1 truncate hover:underline">{u.title}</Link>
                <span className="text-xs text-muted-foreground">{u.type}</span>
                <Badge tone={u.overdue ? "red" : u.days_left <= 3 ? "amber" : "blue"}>{u.overdue ? `En retard · ${formatDate(u.due)}` : `${formatDate(u.due)} · J-${u.days_left}`}</Badge>
              </li>))}
            {!upcoming.length && <li className="px-5 py-6 text-center text-muted-foreground">Aucune échéance proche{Object.keys(dues).length ? "" : " (aucune règle d'échéance définie)"}.</li>}
          </ul>
        </Card>
        <TraceCard />
      </div>
    </div>
  );
}

function TemplateEditor({ typeId, onSaved }: { typeId: string; onSaved: () => void }) {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["template", typeId], queryFn: () => api<{ saved: boolean; template: Template }>(`/templates/${typeId}`) });
  const [tpl, setTpl] = useState<Template | null>(null);
  const [pdf, setPdf] = useState<string | null>(null);
  useEffect(() => { if (data) setTpl(data.template); }, [data]);
  useEffect(() => () => { if (pdf) URL.revokeObjectURL(pdf); }, [pdf]);
  const refresh = () => { qc.invalidateQueries({ queryKey: ["template", typeId] }); onSaved(); };
  const preview = async () => {
    const res = await api<Response>(`/templates/${typeId}/preview`, { raw: true });
    if (pdf) URL.revokeObjectURL(pdf);
    setPdf(URL.createObjectURL(await res.blob()));
  };
  const save = () => tpl && act(() => api(`/templates/${typeId}`, { method: "PUT", body: tpl }), { ok: "Modèle enregistré" }).then((r) => { if (r) { refresh(); void preview(); } });
  const suggest = async () => { const s = await api<Template>(`/templates/${typeId}/suggest`, { method: "POST" }); setTpl(s); toast.message("Proposition d'après votre logo : enregistrez-la pour l'appliquer"); };
  const upload = async (f: File) => {
    const fd = new FormData(); fd.append("file", f);
    const r = await act(() => api<Template>(`/templates/${typeId}/letterhead`, { method: "POST", body: fd }), { ok: "Papier à en-tête importé" });
    if (r) { setTpl(r); refresh(); void preview(); }
  };
  const remove = () => act(() => api(`/templates/${typeId}`, { method: "DELETE" }), { ok: "Modèle supprimé" }).then(() => { refresh(); setPdf(null); });
  if (!tpl) return null;
  return (
    <div className="grid gap-5 xl:grid-cols-[1fr_380px]">
      <Card className="space-y-4 p-5">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={data?.saved ? "green" : "neutral"}>{data?.saved ? (tpl.source === "uploaded" ? "Papier à en-tête importé" : "Modèle enregistré") : "Proposition (non enregistrée)"}</Badge>
          {tpl.palette_from_logo?.length ? <span className="flex items-center gap-1 text-xs text-muted-foreground">Couleurs du logo {tpl.palette_from_logo.map((c) => <span key={c} className="h-3 w-3 rounded-full border" style={{ background: c }} />)}</span> : null}
          <div className="ml-auto flex gap-2">
            <Button size="sm" variant="outline" onClick={suggest}><Sparkles /> Suggérer d'après le logo</Button>
            <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border px-3 py-1.5 text-sm hover:bg-muted"><Upload className="h-4 w-4" /> Importer mon modèle
              <input type="file" accept=".pdf,.png,.jpg,.jpeg" className="hidden" onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} /></label>
          </div>
        </div>
        {tpl.has_letterhead && <p className="rounded-md bg-muted/50 px-3 py-2 text-xs text-muted-foreground">Fond de page : {tpl.letterhead_name ?? "papier à en-tête"} (1re page du fichier). Le contenu est placé sous l'en-tête.</p>}
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Nom du modèle"><Input value={tpl.name} onChange={(e) => setTpl({ ...tpl, name: e.target.value })} /></Field>
          <Field label="Police"><Select value={tpl.font} onChange={(e) => setTpl({ ...tpl, font: e.target.value })}><option value="Helvetica">Sans empattement (Helvetica)</option><option value="Times">Avec empattement (Times)</option><option value="Courier">Machine à écrire (Courier)</option></Select></Field>
          <Field label="Couleur principale"><div className="flex gap-2"><input type="color" value={tpl.primary} onChange={(e) => setTpl({ ...tpl, primary: e.target.value })} className="h-9 w-12 rounded border" /><Input value={tpl.primary} onChange={(e) => setTpl({ ...tpl, primary: e.target.value })} /></div></Field>
          <Field label="Couleur secondaire"><div className="flex gap-2"><input type="color" value={tpl.accent} onChange={(e) => setTpl({ ...tpl, accent: e.target.value })} className="h-9 w-12 rounded border" /><Input value={tpl.accent} onChange={(e) => setTpl({ ...tpl, accent: e.target.value })} /></div></Field>
          <Field label="Logo dans l'en-tête"><Select value={tpl.header} onChange={(e) => setTpl({ ...tpl, header: e.target.value })}><option value="logo_left">À gauche</option><option value="logo_center">Centré</option><option value="logo_right">À droite</option><option value="none">Pas d'en-tête</option></Select></Field>
          <Field label="Pied de page"><Input value={tpl.footer} onChange={(e) => setTpl({ ...tpl, footer: e.target.value })} /></Field>
        </div>
        <div className="flex flex-wrap gap-5">
          <SwitchField checked={tpl.show_logo} onChange={(v) => setTpl({ ...tpl, show_logo: v })} label="Afficher le logo de l'organisation" />
          <SwitchField checked={tpl.show_metadata} onChange={(v) => setTpl({ ...tpl, show_metadata: v })} label="Encadré des métadonnées sous le titre" />
        </div>
        <div className="flex justify-end gap-2">
          {data?.saved && <Button variant="ghost" onClick={remove}><Trash2 /> Supprimer</Button>}
          <Button variant="outline" onClick={preview}><Eye /> Aperçu</Button>
          <Button onClick={save}>Enregistrer le modèle</Button>
        </div>
      </Card>
      <div className="min-h-[480px] overflow-hidden rounded-xl border bg-muted/30">
        {pdf ? <iframe title="Aperçu du modèle" src={pdf} className="h-full min-h-[520px] w-full" />
             : <div className="flex h-full min-h-[480px] items-center justify-center p-6 text-center text-sm text-muted-foreground">Cliquez sur « Aperçu » pour voir une page exemple.</div>}
      </div>
    </div>);
}

function DueEditor({ typeId, fields, rule }: { typeId: string; fields: { value: string; label: string }[]; rule?: DueRule }) {
  const qc = useQueryClient();
  const [r, setR] = useState<DueRule>(rule ?? { field: fields[0]?.value ?? null, offset_days: fields.length ? null : 30, remind_days: [7, 1], notify: "owner", tag_overdue: true });
  const [mode, setMode] = useState<"field" | "offset">(rule ? (rule.field ? "field" : "offset") : fields.length ? "field" : "offset");
  const keys = [["due-rules"], ["due-upcoming"]];
  const save = () => act(() => api(`/due-dates/rules/${typeId}`, { method: "PUT", body: { ...r, field: mode === "field" ? r.field : null, offset_days: mode === "offset" ? r.offset_days : null } }), { ok: "Règle d'échéance enregistrée", qc, keys });
  const remove = () => act(() => api(`/due-dates/rules/${typeId}`, { method: "DELETE" }), { ok: "Règle supprimée", qc, keys });
  return (
    <Card className="space-y-4 p-5">
      <div className="grid gap-3 sm:grid-cols-2">
        <ChoiceCard type="radio" name="due" checked={mode === "field"} onChange={() => { setMode("field"); if (!r.field) setR({ ...r, field: fields[0]?.value ?? null }); }} disabled={!fields.length} title="Date lue dans une métadonnée"
                    description={fields.length ? "Ex. : date d'échéance de la facture, fin de contrat." : "Ce type n'a pas de champ date."} />
        <ChoiceCard type="radio" name="due" checked={mode === "offset"} onChange={() => { setMode("offset"); if (!r.offset_days) setR({ ...r, offset_days: 30 }); }} title="Délai après l'arrivée" description="Ex. : à traiter sous 15 jours après réception." />
      </div>
      {mode === "field" ? (
        <Field label="Champ date"><Select value={r.field ?? ""} onChange={(e) => setR({ ...r, field: e.target.value })}>{fields.map((f) => <option key={f.value} value={f.value}>{f.label}</option>)}</Select></Field>
      ) : (
        <Field label="Échéance (jours après l'arrivée)"><Input type="number" min={1} max={3650} value={r.offset_days ?? 30} onChange={(e) => setR({ ...r, offset_days: Number(e.target.value) })} /></Field>
      )}
      <Field label="Rappels (jours avant l'échéance)" hint="Séparés par des virgules, 5 au plus. Chaque rappel n'est envoyé qu'une fois.">
        <Input value={r.remind_days.join(", ")} onChange={(e) => setR({ ...r, remind_days: e.target.value.split(/[,; ]+/).map(Number).filter((n) => Number.isFinite(n) && n >= 0).slice(0, 5) })} /></Field>
      <div className="flex flex-wrap gap-5">
        <SwitchField checked={r.notify === "owner"} onChange={(v) => setR({ ...r, notify: v ? "owner" : "none" })} label="Prévenir le propriétaire du document" />
        <SwitchField checked={r.tag_overdue} onChange={(v) => setR({ ...r, tag_overdue: v })} label="Tag « en-retard » une fois la date passée" />
      </div>
      <p className="text-xs text-muted-foreground">La durée de conservation (archivage, destruction) se règle dans « Conservation ». Les échéances sont vérifiées toutes les heures.</p>
      <div className="flex justify-end gap-2">{rule && <Button variant="ghost" onClick={remove}><Trash2 /> Supprimer</Button>}<Button onClick={save}>Enregistrer</Button></div>
    </Card>);
}

function ProtectionEditor({ typeId, rule }: { typeId: string; rule?: Protection }) {
  const qc = useQueryClient();
  const [r, setR] = useState<Protection>(rule ?? { anti_ocr: true, fingerprint: true, level: "light", watermark: "" });
  const save = () => act(() => api(`/protection/types/${typeId}`, { method: "PUT", body: r }), { ok: "Protection enregistrée", qc, keys: [["protection"]] });
  const remove = () => act(() => api(`/protection/types/${typeId}`, { method: "DELETE" }), { ok: "Protection retirée", qc, keys: [["protection"]] });
  return (
    <Card className="space-y-4 p-5">
      <div className="flex items-center gap-2">{rule ? <Badge tone="green">Type protégé</Badge> : <Badge tone="neutral">Non protégé</Badge>}</div>
      <div className="grid gap-3 sm:grid-cols-2">
        <ChoiceCard checked={r.anti_ocr} onChange={(v) => setR({ ...r, anti_ocr: v })} icon={FileSearch} title="Copies difficiles à océriser"
                    description="Chaque mot est légèrement incliné et la page reçoit un fond de leurres pâles : la lecture reste normale, l'extraction automatique du texte devient très incomplète." />
        <ChoiceCard checked={r.fingerprint} onChange={(v) => setR({ ...r, fingerprint: v })} icon={Fingerprint} title="Empreinte invisible"
                    description="Un code caché dans les pixels et les propriétés du PDF identifie le téléchargement (qui, quand) si une copie circule." />
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Niveau"><Select value={r.level} onChange={(e) => setR({ ...r, level: e.target.value as Protection["level"] })} disabled={!r.anti_ocr}>
          <option value="light">Léger : lecture très confortable</option><option value="strong">Renforcé : plus de leurres, lecture un peu moins nette</option></Select></Field>
        <Field label="Filigrane visible" optional><Input placeholder="Ex. : Confidentiel" value={r.watermark} onChange={(e) => setR({ ...r, watermark: e.target.value })} disabled={!r.anti_ocr} /></Field>
      </div>
      <div className="rounded-lg border border-amber-300/70 bg-amber-50 px-4 py-3 text-xs leading-5 text-amber-900 dark:bg-amber-950/30 dark:text-amber-200">
        <b>Ce que la protection fait, et ne fait pas.</b> Aucune technique n'empêche totalement un OCR de lire une page qu'un humain peut lire : la protection freine
        l'extraction en masse et l'indexation ailleurs, et l'empreinte permet de remonter à la source d'une fuite. Elle ne résiste pas à une ressaisie, ni à une
        photo ou une impression suivie d'un nettoyage. Elle s'applique aux PDF et aux images, au téléchargement, à l'aperçu et aux partages externes ;
        l'original reste intact dans la GED (recherche, OCR interne) et seul un administrateur peut le télécharger.
      </div>
      <div className="flex justify-end gap-2">{rule && <Button variant="ghost" onClick={remove}><Trash2 /> Retirer la protection</Button>}<Button onClick={save} disabled={!r.anti_ocr && !r.fingerprint}>Protéger ce type</Button></div>
    </Card>);
}

function TraceCard() {
  const [res, setRes] = useState<Trace | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async (f: File) => {
    setBusy(true);
    try { const fd = new FormData(); fd.append("file", f); setRes(await api<Trace>("/protection/trace", { method: "POST", body: fd })); }
    catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  const text = useMemo(() => {
    if (!res) return null;
    if (!res.found) return "Aucune empreinte Doctasens AI dans ce fichier (il a pu être ré-encodé, imprimé ou ne pas venir d'un type protégé).";
    if (!res.known) return `Empreinte ${res.fingerprint} trouvée, mais inconnue de votre organisation.`;
    return null;
  }, [res]);
  return (
    <Card>
      <CardHeader title="Retrouver l'origine d'une copie" description="Déposez un fichier trouvé hors de la GED : s'il porte une empreinte, vous saurez de quel téléchargement il provient." />
      <div className="space-y-3 px-5 pb-5">
        <label className={cn("flex cursor-pointer flex-col items-center gap-1 rounded-lg border border-dashed px-4 py-6 text-sm text-muted-foreground hover:bg-muted/50", busy && "opacity-60")}>
          <Fingerprint className="h-6 w-6" />{busy ? "Analyse…" : "Choisir un PDF ou une image"}
          <input type="file" accept=".pdf,.png" className="hidden" onChange={(e) => e.target.files?.[0] && run(e.target.files[0])} /></label>
        {text && <p className="text-sm text-muted-foreground">{text}</p>}
        {res?.known && <div className="rounded-lg border bg-muted/40 p-3 text-sm">
          <div className="font-medium">{res.document ? <Link className="hover:underline" to={`/documents/${res.document.id}`}>{res.document.title}</Link> : "Document supprimé"}</div>
          <div className="mt-1 text-xs text-muted-foreground">{res.action === "document.shared_copy" ? "Copie remise via un partage externe" : res.action === "document.previewed" ? "Copie affichée en aperçu" : "Copie téléchargée"}
            {" "}par {res.user ? `${res.user.name} (${res.user.email})` : res.actor} le {res.at ? new Date(res.at).toLocaleString() : "?"}{res.ip ? ` depuis ${res.ip}` : ""}.</div>
        </div>}
      </div>
    </Card>);
}
