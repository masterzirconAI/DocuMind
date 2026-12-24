import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Cloud, Code2, FlaskConical, Globe2, KeyRound, Link2, RotateCcw, ScanText, Server, Settings2, ShieldCheck, XCircle } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { cn, formatDateTime } from "@/utils/format";
import { Avatar, Badge, Button, Card, CardHeader, ChoiceCard, Field, FormSection, Input, PageHeader, Select, Switch } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";

type ProviderId = "tesseract" | "ocr_space" | "azure_di" | "google_vision" | "custom_http";
interface OcrCfg {
  provider: ProviderId; languages: string; auto_all: boolean; fallback: boolean; settings: Record<string, string | number>;
  has_secret?: boolean; secret_hint?: string | null; last_test?: { status: string; at: string; latency_ms: number | null; detail: string | null } | null;
}
interface ProviderMeta { name: string; cloud: boolean; needs_key: boolean; description: string; pricing: string; fields: string[] }
interface Overview {
  default: OcrCfg; providers: Record<ProviderId, ProviderMeta>;
  tenants: { id: string; name: string; slug: string; override: OcrCfg | null; effective_provider: ProviderId; auto_all: boolean; usage: Record<string, number> }[];
}
const ICONS: Record<ProviderId, typeof Server> = { tesseract: Server, ocr_space: Globe2, azure_di: Cloud, google_vision: ScanText, custom_http: Code2 };
const LANGS: [string, string][] = [["fra", "Français"], ["eng", "Anglais"], ["deu", "Allemand"], ["spa", "Espagnol"], ["ita", "Italien"], ["ara", "Arabe"]];
const METHOD_LABEL: Record<string, string> = { tesseract: "Tesseract", ocr_space: "OCR.space", azure_di: "Azure", google_vision: "Google", custom_http: "API perso.", tesseract_fallback: "Secours Tesseract" };

export default function PilotOcrPage() {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["platform", "ocr"], queryFn: () => api<Overview>("/platform/ocr") });
  const [edit, setEdit] = useState<{ scope: "default" | string; name: string; cfg: OcrCfg } | null>(null);
  if (!data) return null;
  const d = data.default;
  const reset = async (id: string) => {
    try { await api(`/platform/ocr/tenants/${id}`, { method: "DELETE" }); toast.success("Organisation revenue au moteur par défaut"); qc.invalidateQueries({ queryKey: ["platform", "ocr"] }); }
    catch (e) { toast.error((e as Error).message); }
  };
  const DIcon = ICONS[d.provider];
  return (
    <div className="space-y-6">
      <PageHeader title="OCR des documents" description="Tous les documents entrants sont océrisés automatiquement. Choisissez le moteur par défaut et adaptez-le par organisation." />
      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center gap-4 bg-gradient-to-r from-primary/10 via-violet-500/10 to-transparent p-5">
          <span className="flex size-12 items-center justify-center rounded-2xl gradient-brand text-white"><DIcon className="size-6" /></span>
          <div className="min-w-0 flex-1">
            <div className="text-xs font-medium text-muted-foreground">Moteur par défaut de la plateforme</div>
            <div className="text-lg font-semibold">{data.providers[d.provider].name}</div>
            <div className="mt-1 flex flex-wrap gap-2 text-xs">
              <Badge tone="green">{data.providers[d.provider].pricing}</Badge>
              <Badge tone={d.auto_all ? "blue" : "neutral"}>{d.auto_all ? "OCR automatique de tous les documents" : "OCR selon les réglages par type"}</Badge>
              <Badge tone="outline">Langues : {d.languages.split("+").map((l) => LANGS.find(([c]) => c === l)?.[1] ?? l).join(", ")}</Badge>
              {d.provider !== "tesseract" && d.fallback && <Badge tone="outline">Secours Tesseract</Badge>}
            </div>
          </div>
          <Button onClick={() => setEdit({ scope: "default", name: "Plateforme (par défaut)", cfg: d })}><Settings2 /> Modifier</Button>
        </div>
      </Card>

      <Card>
        <CardHeader icon={ShieldCheck} title="Par organisation" description="Une organisation sans réglage propre suit le moteur par défaut. Pages océrisées ce mois-ci, par moteur." />
        <div className="divide-y divide-border/60">
          {data.tenants.map((t) => {
            const p = data.providers[t.effective_provider];
            const I = ICONS[t.effective_provider];
            const pages = Object.entries(t.usage);
            return (
              <div key={t.id} className="flex flex-wrap items-center gap-4 px-5 py-3">
                <Avatar name={t.name} className="size-9" />
                <div className="min-w-0 flex-1"><div className="font-medium">{t.name}</div><div className="text-xs text-muted-foreground">{t.slug}</div></div>
                <div className="flex w-56 items-center gap-2 text-sm"><I className="size-4 text-primary" /> {p.name}
                  {t.override ? <Badge tone="blue">Personnalisé</Badge> : <Badge tone="neutral">Défaut</Badge>}</div>
                <div className="hidden w-64 flex-wrap gap-1 text-xs md:flex">
                  {pages.length ? pages.map(([m, n]) => <span key={m} className="rounded-full bg-muted px-2 py-0.5"><b className="tabular-nums">{n}</b> {METHOD_LABEL[m] ?? m}</span>)
                    : <span className="text-muted-foreground">Aucune page ce mois-ci</span>}
                </div>
                <div className="flex gap-1">
                  <Button size="sm" variant="outline" onClick={() => setEdit({ scope: t.id, name: t.name, cfg: t.override ?? { ...d, has_secret: false, secret_hint: null, last_test: null } })}>
                    <Settings2 /> {t.override ? "Modifier" : "Personnaliser"}</Button>
                  {t.override && <Button size="sm" variant="ghost" onClick={() => reset(t.id)} title="Revenir au moteur par défaut"><RotateCcw /></Button>}
                </div>
              </div>);
          })}
        </div>
      </Card>
      {edit && <OcrEditor key={edit.scope} scope={edit.scope} name={edit.name} initial={edit.cfg} providers={data.providers} onClose={() => setEdit(null)} />}
    </div>
  );
}

function OcrEditor({ scope, name, initial, providers, onClose }: { scope: string; name: string; initial: OcrCfg; providers: Overview["providers"]; onClose: () => void }) {
  const qc = useQueryClient();
  const [f, setF] = useState<OcrCfg>(structuredClone(initial));
  const [secret, setSecret] = useState("");
  const [busy, setBusy] = useState<"" | "test" | "save">("");
  const [result, setResult] = useState<{ status: string; latency_ms: number | null; excerpt?: string; detail: string | null } | null>(null);
  const meta = providers[f.provider];
  const sameProvider = initial.provider === f.provider;
  const langs = f.languages.split("+");
  const body = () => ({ provider: f.provider, languages: f.languages, auto_all: f.auto_all, fallback: f.fallback, settings: f.settings, secret: secret || null });
  const url = scope === "default" ? "/platform/ocr/default" : `/platform/ocr/tenants/${scope}`;
  const test = async () => {
    setBusy("test"); setResult(null);
    try { setResult(await api("/platform/ocr/test", { method: "POST", body: body(), query: scope === "default" ? {} : { tenant_id: scope } })); }
    catch (e) { toast.error((e as Error).message); } finally { setBusy(""); }
  };
  const save = async () => {
    setBusy("save");
    try { await api(url, { method: "PUT", body: body() }); toast.success("Moteur OCR enregistré"); qc.invalidateQueries({ queryKey: ["platform", "ocr"] }); onClose(); }
    catch (e) { toast.error((e as Error).message); } finally { setBusy(""); }
  };
  const set = (k: string, v: string | number) => setF({ ...f, settings: { ...f.settings, [k]: v } });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} size="xl" title={`Moteur OCR — ${name}`}
            description="Un moteur en ligne n'est enregistré qu'après un test réussi sur une image de contrôle."
            footer={<div className="flex w-full items-center justify-between gap-3">
              <div className="min-w-0 text-sm" aria-live="polite">
                {result && (result.status === "ok"
                  ? <span className="inline-flex items-center gap-1.5 text-success"><CheckCircle2 className="size-4" /> Test réussi en {result.latency_ms} ms</span>
                  : <span className="inline-flex items-center gap-1.5 text-destructive"><XCircle className="size-4" /> {result.detail}</span>)}
              </div>
              <span className="flex shrink-0 gap-2"><Button variant="outline" onClick={onClose}>Annuler</Button>
                <Button variant="outline" loading={busy === "test"} onClick={test}><FlaskConical /> Tester</Button>
                <Button loading={busy === "save"} onClick={save}>Enregistrer</Button></span>
            </div>}>
      <div className="space-y-6">
        <FormSection title="Fournisseur" icon={ScanText}>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {(Object.keys(providers) as ProviderId[]).map((id) => (
              <ChoiceCard key={id} type="radio" name="ocr-provider" checked={f.provider === id} onChange={() => { setF({ ...f, provider: id, settings: id === initial.provider ? initial.settings : {} }); setResult(null); }}
                          icon={ICONS[id]} title={<span className="flex flex-wrap items-center gap-1.5">{providers[id].name}{id === "tesseract" && <Badge tone="green">Recommandé</Badge>}</span>}
                          description={<><span className="block">{providers[id].description}</span><span className="mt-1 block font-medium text-foreground/80">{providers[id].pricing}</span></>} />))}
          </div>
        </FormSection>

        {meta.cloud && (
          <FormSection title="Connexion" icon={KeyRound} description="La clé est chiffrée sur le serveur et n'est jamais réaffichée.">
            <div className="grid gap-4 sm:grid-cols-2">
              {(meta.needs_key || f.provider === "custom_http") && (
                <Field label="Clé d'API" required={meta.needs_key && !(sameProvider && initial.has_secret)} optional={f.provider === "custom_http"}
                       hint={sameProvider && initial.has_secret ? `Clé enregistrée (${initial.secret_hint ?? "••••"}) — laissez vide pour la conserver.` : undefined}>
                  <Input icon={KeyRound} type="password" autoComplete="off" value={secret} onChange={(e) => setSecret(e.target.value)} placeholder={sameProvider && initial.has_secret ? "••••••••" : "Collez la clé ici"} />
                </Field>)}
              {meta.fields.includes("endpoint") && (
                <Field label={f.provider === "azure_di" ? "Point de terminaison Azure" : "Adresse de l'API"} required
                       hint={f.provider === "azure_di" ? "Ex. : https://mon-ressource.cognitiveservices.azure.com — choisissez une région européenne." : "HTTPS uniquement ; les réseaux privés sont refusés."}>
                  <Input icon={Link2} value={String(f.settings.endpoint ?? "")} onChange={(e) => set("endpoint", e.target.value)} placeholder="https://" />
                </Field>)}
              {meta.fields.includes("engine") && (
                <Field label="Moteur OCR.space" hint="Le moteur 2 est plus précis sur les chiffres et les documents mis en page.">
                  <Select value={String(f.settings.engine ?? 2)} onChange={(e) => set("engine", Number(e.target.value))}><option value="2">Moteur 2 (recommandé)</option><option value="1">Moteur 1 (plus de langues)</option></Select>
                </Field>)}
              {meta.fields.includes("key_header") && (
                <Field label="En-tête de la clé" hint="Ex. : Authorization, X-API-Key"><Input value={String(f.settings.key_header ?? "Authorization")} onChange={(e) => set("key_header", e.target.value)} /></Field>)}
              {meta.fields.includes("json_path") && (
                <Field label="Chemin du texte dans la réponse" required hint="Ex. : result.text ou pages.0.content"><Input icon={Code2} value={String(f.settings.json_path ?? "")} onChange={(e) => set("json_path", e.target.value)} placeholder="result.text" /></Field>)}
            </div>
          </FormSection>)}

        <FormSection title="Comportement" icon={Settings2}>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="flex items-start justify-between gap-3 rounded-xl border border-border/80 p-3 text-sm">
              <span><span className="font-medium">OCR automatique de tous les documents entrants</span><span className="block text-xs text-muted-foreground">Sinon, l'OCR suit le module de l'organisation et le réglage de chaque type documentaire.</span></span>
              <Switch checked={f.auto_all} onChange={(v) => setF({ ...f, auto_all: v })} label="OCR automatique" />
            </label>
            <label className={cn("flex items-start justify-between gap-3 rounded-xl border border-border/80 p-3 text-sm", !meta.cloud && "opacity-50")}>
              <span><span className="font-medium">Secours Tesseract</span><span className="block text-xs text-muted-foreground">Si le fournisseur échoue (quota, panne), la page est traitée par Tesseract et l'événement est journalisé.</span></span>
              <Switch checked={f.fallback} onChange={(v) => setF({ ...f, fallback: v })} label="Secours Tesseract" disabled={!meta.cloud} />
            </label>
          </div>
          <div>
            <div className="mb-1.5 text-sm font-medium">Langues des documents</div>
            <div className="flex flex-wrap gap-2">
              {LANGS.map(([c, l]) => {
                const on = langs.includes(c);
                return <button key={c} type="button" aria-pressed={on} onClick={() => { const next = on ? langs.filter((x) => x !== c) : [...langs, c]; if (next.length) setF({ ...f, languages: next.join("+") }); }}
                               className={cn("rounded-full border px-3 py-1 text-sm transition", on ? "border-primary bg-primary text-primary-foreground" : "border-border hover:border-primary/40")}>{l}</button>;
              })}
            </div>
          </div>
        </FormSection>
        {result?.excerpt && <div className="rounded-xl border border-border/80 bg-muted/30 p-3 text-xs"><div className="mb-1 font-medium">Texte reconnu sur l'image de contrôle</div><pre className="whitespace-pre-wrap font-mono">{result.excerpt}</pre></div>}
        {initial.last_test && sameProvider && <p className="text-xs text-muted-foreground">Dernier test : {initial.last_test.status === "ok" ? "réussi" : "échoué"} le {formatDateTime(initial.last_test.at)}{initial.last_test.latency_ms ? ` (${initial.last_test.latency_ms} ms)` : ""}.</p>}
      </div>
    </Dialog>
  );
}
