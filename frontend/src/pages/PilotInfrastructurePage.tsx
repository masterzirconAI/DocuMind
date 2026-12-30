import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, CheckCircle2, ChevronRight, Cloud, Database, Download, ExternalLink, FileText, Folder, FolderOpen, Home, KeyRound, Loader2, Power, PowerOff, RefreshCw, Save, ScanSearch, XCircle } from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import { act } from "@/lib/act";
import { t } from "@/i18n";
import { formatDateTime } from "@/utils/format";
import { Badge, Button, Card, CardHeader, Field, Input, PageHeader, Switch } from "@/components/ui/primitives";

type DbHealth = { status: "CONNECTED" | "DISCONNECTED"; provider: string; database: string | null; version: string | null;
  latency_ms: number; checked_at?: string; error_code?: string; detail?: string | null };
type Check = { status: string; latency_ms: number | null; detail: string | null; at: string; data: Record<string, unknown> };
type Config = {
  configured: boolean; provider_label: string; connection_type: string; protocol: string; account_id: string; endpoint_url: string;
  bucket: string; region: string; storage_mode: string; public_access: boolean; enabled: boolean; versioning: string;
  access_key_id_hint: string | null; secret_access_key_set: boolean; ready_to_enable: boolean; default_provider: string;
  last_test: { status: string; at: string; latency_ms: number | null; detail: string | null; write_ok: boolean | null; current: boolean } | null;
  reconciliation: Check | null;
};
type Op = { id: string; tenant: string; operation: string; provider: string; status: string; version: number | null; size: number | null; error: string | null; created_at: string };

const STATUS_LABEL: Record<string, string> = {
  CONNECTED: "Connecté", DISCONNECTED: "Déconnecté", INVALID_CREDENTIALS: "Identifiants invalides", BUCKET_NOT_FOUND: "Bucket introuvable",
  ACCESS_DENIED: "Accès refusé", ENDPOINT_UNREACHABLE: "Point de terminaison injoignable", CONFIGURATION_ERROR: "Erreur de configuration",
  CONSISTENT: "Cohérent", INCONSISTENT: "Écarts détectés",
};
const tone = (s?: string | null) => (s === "CONNECTED" || s === "CONSISTENT" ? "green" : s ? "red" : "neutral") as "green" | "red" | "neutral";

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return <div className="flex items-baseline justify-between gap-4 border-b py-2 text-sm last:border-0"><span className="text-muted-foreground">{t(label)}</span><span className="text-right font-medium">{children}</span></div>;
}

/** Pilot · Infrastructure & storage — database health and Cloudflare R2 configuration (platform administrators). */
export default function PilotInfrastructurePage() {
  const overview = useQuery({ queryKey: ["infra-providers"], queryFn: () => api<Overview>("/platform/infrastructure/storage/providers") });
  const [tab, setTab] = useState<Code | null>(null);
  const current: Code = tab ?? overview.data?.active ?? "r2";
  return (
    <div className="space-y-6">
      <PageHeader title={t("Infrastructure & stockage")} description={t("État de la base de données et stockage des documents : Cloudflare R2, Amazon S3, Azure Blob ou Azure Files. Réservé aux administrateurs de la plateforme.")} />
      <div className="grid gap-6 xl:grid-cols-[1fr_1.4fr]">
        <DatabaseCard />
        <div className="space-y-3">
          <ProviderTabs overview={overview.data} value={current} onChange={setTab} />
          {current === "r2" ? <StorageCard /> : overview.data && <ProviderCard key={current} p={overview.data.providers.find((x) => x.code === current)!} />}
        </div>
      </div>
      <BucketBrowserCard provider={current} />
      <OperationsCard />
    </div>
  );
}

type Code = "r2" | "s3" | "azure_blob" | "azure_files";
type Provider = {
  code: Exclude<Code, "r2">; label: string; settings_fields: string[]; secret_fields: string[]; required: string[]; console: string; how: string;
  configured: boolean; enabled: boolean; settings: Record<string, string>; secrets_set: string[]; secret_hint: string | null; documents: number;
  ready_to_enable: boolean; last_test: { status: string; at: string; latency_ms: number | null; detail: string | null; write_ok: boolean | null; current: boolean } | null;
};
type Overview = { active: Code | null; default_provider: string; r2: { configured: boolean; enabled: boolean; documents: number }; providers: Provider[] };

const PROVIDER_META: Record<Code, { label: string; short: string; container: string }> = {
  r2: { label: "Cloudflare R2", short: "R2", container: "bucket" },
  s3: { label: "Amazon S3", short: "S3", container: "bucket" },
  azure_blob: { label: "Azure Blob Storage", short: "Azure Blob", container: "conteneur" },
  azure_files: { label: "Azure Files", short: "Azure Files", container: "partage" },
};
const FIELD: Record<string, { label: string; hint?: string; placeholder?: string; secret?: boolean }> = {
  region: { label: "Région", placeholder: "eu-west-3", hint: "Paris : eu-west-3 · Francfort : eu-central-1" },
  bucket: { label: "Bucket", placeholder: "filewit-documents" },
  endpoint_url: { label: "Point de terminaison (optionnel)", placeholder: "https://s3.gra.io.cloud.ovh.net", hint: "Uniquement pour un service compatible S3 (OVHcloud, Scaleway, Wasabi, MinIO…). Vide pour Amazon S3." },
  account_name: { label: "Nom du compte de stockage", placeholder: "filewitstorage", hint: "3 à 24 lettres minuscules ou chiffres" },
  container: { label: "Conteneur", placeholder: "documents" },
  share: { label: "Partage de fichiers", placeholder: "documents" },
  endpoint_suffix: { label: "Suffixe du point de terminaison (optionnel)", placeholder: "core.windows.net", hint: "À changer seulement pour un cloud Azure souverain" },
  access_key_id: { label: "Access Key ID", secret: true },
  secret_access_key: { label: "Secret Access Key", secret: true },
  account_key: { label: "Clé d'accès du compte", secret: true, hint: "Compte de stockage → Clés d'accès" },
  sas_token: { label: "Jeton SAS (à la place de la clé)", secret: true, hint: "Lecture, écriture, suppression et liste. Sans clé, les téléchargements passent par l'API." },
};

/** Which platform storage the Pilot is looking at, and which one receives new documents. */
function ProviderTabs({ overview, value, onChange }: { overview?: Overview; value: Code; onChange: (c: Code) => void }) {
  const state = (c: Code) => c === "r2" ? overview?.r2 : overview?.providers.find((p) => p.code === c);
  return (
    <div role="tablist" aria-label={t("Fournisseur de stockage")} className="grid grid-cols-2 gap-1 rounded-xl border bg-muted/50 p-1 sm:grid-cols-4" data-testid="storage-provider-tabs">
      {(Object.keys(PROVIDER_META) as Code[]).map((c) => {
        const st = state(c);
        return (
          <button key={c} role="tab" aria-selected={value === c} onClick={() => onChange(c)} data-testid={`storage-tab-${c}`}
                  className={`flex items-center justify-center gap-2 rounded-lg px-3 py-2 text-sm font-medium transition ${value === c ? "bg-card text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground"}`}>
            <span className={`size-2 rounded-full ${st?.enabled ? "bg-success" : st?.configured ? "bg-amber-400" : "bg-muted-foreground/30"}`}
                  title={st?.enabled ? t("Reçoit les nouveaux documents") : st?.configured ? t("Configuré, non activé") : t("Non configuré")} />
            {t(PROVIDER_META[c].short)}
          </button>);
      })}
    </div>
  );
}

/** Amazon S3 / Azure Blob / Azure Files as the platform storage: configure, test with a write, enable. */
function ProviderCard({ p }: { p: Provider }) {
  const qc = useQueryClient();
  const keys = [["infra-providers"], ["infra-storage"], ["infra-browse"]];
  const [f, setF] = useState<Record<string, string>>(() => ({ ...p.settings }));
  const [sec, setSec] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [res, setRes] = useState<{ status: string; detail?: string; latency_ms?: number | null } | null>(null);
  const base = `/platform/infrastructure/storage/providers/${p.code}`;
  const run = async (name: string, fn: () => Promise<unknown>, ok?: string) => { setBusy(name); const r = await act(fn, { ok, qc, keys }); setBusy(null); return r; };
  const save = () => run("save", () => api(base, { method: "PUT", body: { settings: f, secrets: sec } }), t("Configuration enregistrée")).then((r) => r && setSec({}));
  const test = () => run("test", () => api<{ status: string; detail?: string; latency_ms?: number | null }>(`${base}/test`, { method: "POST", body: { write_test: true } }))
    .then((r) => r && setRes(r as { status: string }));
  const lt = res ?? p.last_test;
  const missing = p.required.filter((k) => !(f[k] || sec[k] || p.secrets_set.includes(k)));
  const isAzure = p.code !== "s3";
  return (
    <Card>
      <CardHeader title={`${t("Stockage des fichiers")} · ${p.label}`}
                  description={t(isAzure ? "Stockage Microsoft Azure, accès privé. Les fichiers sont rangés par organisation, service, document et version." : "API S3, HTTPS, bucket privé. Les fichiers sont rangés par organisation, service, document et version.")}
                  actions={<Badge tone={p.enabled ? "green" : "neutral"}>{p.enabled ? t("Activé pour les nouveaux documents") : t("Désactivé")}</Badge>} />
      <div className="space-y-4 p-5">
        <div className="flex items-start gap-2 rounded-lg bg-muted/50 p-3 text-xs text-muted-foreground">
          <Cloud className="mt-0.5 size-3.5 shrink-0" />
          <p className="flex-1">{t(p.how)} <a href={p.console} target="_blank" rel="noreferrer" className="font-medium text-primary hover:underline">{t(isAzure ? "Ouvrir le portail Azure" : "Ouvrir la console AWS")}</a></p>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          {p.settings_fields.map((k) => (
            <Field key={k} label={`${t(FIELD[k]?.label ?? k)}${p.required.includes(k) ? " *" : ""}`} hint={FIELD[k]?.hint ? t(FIELD[k].hint!) : undefined}>
              <Input value={f[k] ?? ""} placeholder={FIELD[k]?.placeholder} data-testid={`ps-${k}`}
                     onChange={(e) => setF({ ...f, [k]: ["bucket", "account_name", "container", "share"].includes(k) ? e.target.value.toLowerCase().trim() : e.target.value })} />
            </Field>))}
          {p.secret_fields.map((k) => {
            const stored = p.secrets_set.includes(k);
            return (
              <Field key={k} label={`${t(FIELD[k]?.label ?? k)}${p.required.includes(k) ? " *" : ""}`}
                     hint={stored ? t("Enregistrée (chiffrée, jamais réaffichée) — laisser vide pour la conserver") : FIELD[k]?.hint ? t(FIELD[k].hint!) : t("Chiffrée côté serveur, jamais réaffichée")}>
                <Input type="password" autoComplete="new-password" value={sec[k] ?? ""} placeholder={stored ? "••••••••••••" : ""} data-testid={`ps-${k}`}
                       onChange={(e) => setSec({ ...sec, [k]: e.target.value })} />
              </Field>);
          })}
        </div>
        {isAzure && <p className="text-xs text-muted-foreground">{t("Renseignez la clé d'accès ou un jeton SAS : l'un des deux suffit.")}</p>}
        <div className="flex flex-wrap items-center gap-2">
          <Button loading={busy === "save"} onClick={save} disabled={missing.length > 0} title={missing.length ? `${t("Champs requis")} : ${missing.map((k) => t(FIELD[k]?.label ?? k)).join(", ")}` : ""}>
            <Save /> {t("Enregistrer la configuration")}</Button>
          <Button variant="outline" loading={busy === "test"} disabled={!p.configured} onClick={test}><Activity /> {t("Tester avec essai d'écriture")}</Button>
          <span className="flex-1" />
          {p.enabled
            ? <Button variant="outline" loading={busy === "off"} onClick={() => run("off", () => api(`${base}/disable`, { method: "POST" }), t("Stockage désactivé pour les nouveaux documents"))}><PowerOff /> {t("Désactiver")}</Button>
            : <Button loading={busy === "on"} disabled={!p.ready_to_enable} data-testid="ps-enable"
                      title={p.ready_to_enable ? t("Les nouveaux documents iront ici ; le stockage actuel cesse d'en recevoir") : t("Un test réussi avec essai d'écriture sur la configuration actuelle est requis")}
                      onClick={() => run("on", () => api(`${base}/enable`, { method: "POST" }), `${p.label} ${t("activé pour les nouveaux documents")}`)}><Power /> {t("Activer")}</Button>}
        </div>
        {lt && (
          <div className={`flex items-start gap-3 rounded-lg border p-3 text-sm ${lt.status === "CONNECTED" ? "border-success/30 bg-success/5" : "border-destructive/30 bg-destructive/5"}`}>
            {lt.status === "CONNECTED" ? <CheckCircle2 className="mt-0.5 size-4 text-success" /> : <XCircle className="mt-0.5 size-4 text-destructive" />}
            <div className="flex-1">
              <div className="font-medium">{t(STATUS_LABEL[lt.status] ?? lt.status)} <span className="font-mono text-xs text-muted-foreground">{lt.status}</span></div>
              <div className="text-muted-foreground">{lt.detail}{lt.latency_ms != null ? ` · ${lt.latency_ms} ms` : ""}</div>
              {p.last_test && p.last_test.status === "CONNECTED" && !p.last_test.current && <div className="text-xs text-warning">{t("La configuration a changé depuis ce test : testez à nouveau avant d'activer.")}</div>}
            </div>
          </div>)}
        <div className="flex items-start gap-2 text-xs text-muted-foreground"><KeyRound className="mt-0.5 size-3.5 shrink-0" />
          <p>{t("Un seul stockage de plateforme reçoit les nouveaux documents. En activer un autre ne déplace rien : les documents existants restent où ils sont et restent lisibles.")}{p.documents ? ` ${p.documents} ${t("document(s) rangé(s) ici.")}` : ""}</p></div>
      </div>
    </Card>
  );
}

function DatabaseCard() {
  const qc = useQueryClient();
  const last = useQuery({ queryKey: ["infra-db"], queryFn: () => api<{ last: Check | null; history: Check[] }>("/platform/infrastructure/database-health") });
  const [live, setLive] = useState<DbHealth | null>(null);
  const [busy, setBusy] = useState(false);
  const test = async () => {
    setBusy(true);
    const r = await act(() => api<DbHealth>("/platform/infrastructure/database-health/test", { method: "POST" }), { qc, keys: [["infra-db"]] });
    if (r) setLive(r);
    setBusy(false);
  };
  useEffect(() => { void test(); }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  const status = live?.status ?? last.data?.last?.status;
  return (
    <Card>
      <CardHeader title={t("Base de données")} description={t("Test réel et non destructif (SELECT 1) sur une connexion dédiée.")}
                  actions={<Button size="sm" variant="outline" loading={busy} onClick={test}><RefreshCw /> {t("Tester la connexion")}</Button>} />
      <div className="p-5">
        <div className="mb-4 flex items-center gap-3">
          <div className={`flex size-10 items-center justify-center rounded-full ${status === "CONNECTED" ? "bg-success/10 text-success" : "bg-destructive/10 text-destructive"}`}><Database className="size-5" /></div>
          <div><div className="font-semibold">{t(STATUS_LABEL[status ?? ""] ?? "Non testé")}</div>
            {live?.detail && <div className="text-xs text-destructive">{live.detail}</div>}</div>
        </div>
        <Row label="Fournisseur">{live?.provider ?? "—"}</Row>
        <Row label="Base">{live?.database ?? "—"}</Row>
        <Row label="Version">{live?.version ?? "—"}</Row>
        <Row label="Temps de réponse">{live ? `${live.latency_ms} ms` : "—"}</Row>
        <Row label="Dernier contrôle">{live?.checked_at ? formatDateTime(live.checked_at) : last.data?.last ? formatDateTime(last.data.last.at) : "—"}</Row>
        {!!last.data?.history.length && (
          <div className="mt-4 flex items-end gap-1" aria-label={t("Historique des temps de réponse")}>
            {last.data.history.slice().reverse().map((h, i) => (
              <div key={i} title={`${formatDateTime(h.at)} · ${h.latency_ms ?? "—"} ms`} className={`w-3 rounded-sm ${h.status === "CONNECTED" ? "bg-success/60" : "bg-destructive/70"}`}
                   style={{ height: `${Math.max(6, Math.min(40, (h.latency_ms ?? 40) / 5))}px` }} />))}
          </div>)}
      </div>
    </Card>
  );
}

function StorageCard() {
  const qc = useQueryClient();
  const keys = [["infra-storage"], ["infra-ops"], ["infra-providers"]];
  const { data: cfg } = useQuery({ queryKey: ["infra-storage"], queryFn: () => api<Config>("/platform/infrastructure/storage/config") });
  const [f, setF] = useState({ account_id: "", endpoint_url: "", bucket: "", region: "auto", access_key_id: "", secret_access_key: "" });
  const [endpointEdited, setEndpointEdited] = useState(false);
  const [writeTest, setWriteTest] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [lastResult, setLastResult] = useState<{ status: string; detail?: string; latency_ms?: number | null } | null>(null);
  useEffect(() => {
    if (cfg) setF((x) => ({ ...x, account_id: cfg.account_id, endpoint_url: cfg.endpoint_url, bucket: cfg.bucket, region: cfg.region }));
  }, [cfg]);
  const setAccount = (account_id: string) => setF((x) => ({ ...x, account_id,
    endpoint_url: endpointEdited ? x.endpoint_url : account_id ? `https://${account_id}.r2.cloudflarestorage.com` : "https://{ACCOUNT_ID}.r2.cloudflarestorage.com" }));
  const run = async (name: string, fn: () => Promise<unknown>, ok?: string) => { setBusy(name); const r = await act(fn, { ok, qc, keys }); setBusy(null); return r; };
  const save = () => run("save", () => api("/platform/infrastructure/storage/config", { method: "PUT", body: {
    account_id: f.account_id || null, endpoint_url: f.endpoint_url.includes("{ACCOUNT_ID}") ? null : f.endpoint_url || null, bucket: f.bucket, region: f.region,
    access_key_id: f.access_key_id || null, secret_access_key: f.secret_access_key || null } }), t("Configuration enregistrée"))
    .then((r) => r && setF((x) => ({ ...x, access_key_id: "", secret_access_key: "" })));
  const test = () => run("test", () => api<{ status: string; detail?: string; latency_ms?: number | null }>("/platform/infrastructure/storage/test-connection", { method: "POST", body: { write_test: writeTest } }))
    .then((r) => r && setLastResult(r as { status: string }));
  if (!cfg) return <Card className="p-6 text-sm text-muted-foreground">{t("Chargement…")}</Card>;
  const lt = lastResult ?? cfg.last_test;
  return (
    <Card>
      <CardHeader title={`${t("Stockage des fichiers")} · ${cfg.provider_label}`}
                  description={`${cfg.connection_type} · ${cfg.protocol.toUpperCase()} · ${t("bucket privé, accès public désactivé")} · ${t(cfg.versioning)}`}
                  actions={<Badge tone={cfg.enabled ? "green" : "neutral"}>{cfg.enabled ? t("Activé pour les nouveaux documents") : t("Désactivé")}</Badge>} />
      <div className="space-y-4 p-5">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t("Account ID")} hint={t("L'adresse est générée automatiquement, et reste modifiable.")}><Input value={f.account_id} onChange={(e) => setAccount(e.target.value.trim())} placeholder="0123456789abcdef…" /></Field>
          <Field label={t("Point de terminaison (HTTPS)")}><Input value={f.endpoint_url} onChange={(e) => { setEndpointEdited(true); setF({ ...f, endpoint_url: e.target.value }); }} /></Field>
          <Field label={t("Bucket")}><Input value={f.bucket} onChange={(e) => setF({ ...f, bucket: e.target.value.toLowerCase() })} /></Field>
          <Field label={t("Région")}><Input value={f.region} onChange={(e) => setF({ ...f, region: e.target.value })} /></Field>
          <Field label={t("Access Key ID")} hint={cfg.access_key_id_hint ? `${t("Enregistrée")} : ${cfg.access_key_id_hint} — ${t("laisser vide pour la conserver")}` : t("Jeton API R2 (lecture et écriture sur ce bucket)")}>
            <Input value={f.access_key_id} onChange={(e) => setF({ ...f, access_key_id: e.target.value })} autoComplete="off" placeholder={cfg.access_key_id_hint ?? ""} /></Field>
          <Field label={t("Secret Access Key")} hint={cfg.secret_access_key_set ? t("Enregistrée (chiffrée, jamais réaffichée) — laisser vide pour la conserver") : t("Chiffrée côté serveur, jamais réaffichée")}>
            <Input type="password" value={f.secret_access_key} onChange={(e) => setF({ ...f, secret_access_key: e.target.value })} autoComplete="new-password" placeholder={cfg.secret_access_key_set ? "••••••••••••" : ""} /></Field>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button loading={busy === "save"} onClick={save} disabled={!f.bucket}><Save /> {cfg.access_key_id_hint ? t("Enregistrer / changer les identifiants") : t("Enregistrer la configuration")}</Button>
          <Button variant="outline" loading={busy === "test"} disabled={!cfg.configured} onClick={test}><Activity /> {t("Tester la connexion")}</Button>
          <label className="flex items-center gap-2 text-sm text-muted-foreground"><Switch checked={writeTest} onChange={setWriteTest} label={t("avec essai d'écriture")} /> {t("avec essai d'écriture")}</label>
          <span className="flex-1" />
          {cfg.enabled
            ? <Button variant="outline" loading={busy === "off"} onClick={() => run("off", () => api("/platform/infrastructure/storage/disable", { method: "POST" }), t("R2 désactivé pour les nouveaux documents"))}><PowerOff /> {t("Désactiver")}</Button>
            : <Button loading={busy === "on"} disabled={!cfg.ready_to_enable} title={cfg.ready_to_enable ? "" : t("Un test réussi avec essai d'écriture sur la configuration actuelle est requis")}
                      onClick={() => run("on", () => api("/platform/infrastructure/storage/enable", { method: "POST" }), t("R2 activé pour les nouveaux documents"))}><Power /> {t("Activer")}</Button>}
        </div>
        {lt && (
          <div className={`flex items-start gap-3 rounded-lg border p-3 text-sm ${lt.status === "CONNECTED" ? "border-success/30 bg-success/5" : "border-destructive/30 bg-destructive/5"}`} data-testid="r2-test-result">
            {lt.status === "CONNECTED" ? <CheckCircle2 className="mt-0.5 size-4 text-success" /> : <XCircle className="mt-0.5 size-4 text-destructive" />}
            <div className="flex-1">
              <div className="font-medium">{t(STATUS_LABEL[lt.status] ?? lt.status)} <span className="font-mono text-xs text-muted-foreground">{lt.status}</span></div>
              <div className="text-muted-foreground">{lt.detail}{lt.latency_ms != null ? ` · ${lt.latency_ms} ms` : ""}{"at" in lt && lt.at ? ` · ${formatDateTime(lt.at as string)}` : ""}</div>
              {cfg.last_test && cfg.last_test.status === "CONNECTED" && !cfg.last_test.current && <div className="text-xs text-warning">{t("La configuration a changé depuis ce test : testez à nouveau avant d'activer.")}</div>}
            </div>
          </div>)}
        <div className="flex items-start gap-2 text-xs text-muted-foreground"><KeyRound className="mt-0.5 size-3.5 shrink-0" />
          <p>{t("Une fois R2 activé, les nouveaux documents y sont rangés ; sinon ils vont dans le stockage par défaut")} (<b>{cfg.default_provider}</b>). {t("Les documents existants restent où ils sont et restent lisibles, même si R2 est désactivé. Avant d'y stocker des documents clients, vérifiez la juridiction du bucket (UE recommandée) et le contrat avec Cloudflare.")}</p></div>
      </div>
    </Card>
  );
}

function OperationsCard() {
  const qc = useQueryClient();
  const [filter, setFilter] = useState("");
  const ops = useQuery({ queryKey: ["infra-ops", filter], queryFn: () => api<Op[]>("/platform/infrastructure/storage/operations", { query: { status: filter || undefined } }) });
  const cfg = useQuery({ queryKey: ["infra-storage"], queryFn: () => api<Config>("/platform/infrastructure/storage/config") });
  const [busy, setBusy] = useState(false);
  const [rec, setRec] = useState<{ status: string; objects: number; versions: number; orphans: number; missing: number; orphan_samples: string[]; missing_samples: string[] } | null>(null);
  const reconcile = async () => { setBusy(true); const r = await act(() => api<typeof rec>("/platform/infrastructure/storage/reconcile", { method: "POST" }), { qc, keys: [["infra-storage"]] }); if (r) setRec(r); setBusy(false); };
  const last = rec ?? (cfg.data?.reconciliation ? { status: cfg.data.reconciliation.status, ...(cfg.data.reconciliation.data as { objects: number; versions: number; orphans: number; missing: number }), orphan_samples: [], missing_samples: [] } : null);
  return (
    <Card>
      <CardHeader title={t("Opérations de stockage & cohérence")} description={t("Chaque écriture est tracée. Le contrôle de cohérence compare R2 et la base sans rien supprimer.")}
                  actions={<Button size="sm" variant="outline" loading={busy} disabled={!cfg.data?.configured} onClick={reconcile}><ScanSearch /> {t("Contrôler la cohérence")}</Button>} />
      <div className="space-y-4 p-5">
        {last && (
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <Badge tone={tone(last.status)}>{t(STATUS_LABEL[last.status] ?? last.status)}</Badge>
            <span>{last.objects} {t("objets")} · {last.versions} {t("versions")} · <b>{last.orphans}</b> {t("orphelin(s)")} · <b>{last.missing}</b> {t("manquant(s)")}</span>
            {[...last.orphan_samples.map((k) => `${t("orphelin")} · ${k}`), ...last.missing_samples.map((k) => `${t("manquant")} · ${k}`)].slice(0, 6).map((k) =>
              <code key={k} className="block w-full truncate rounded bg-muted px-2 py-1 text-xs">{k}</code>)}
          </div>)}
        <div className="flex gap-1 text-sm">
          {[["", "Toutes"], ["failed", "En échec"], ["pending", "En cours"]].map(([v, l]) => (
            <button key={v} onClick={() => setFilter(v)} className={`rounded-md px-3 py-1 ${filter === v ? "bg-accent font-medium text-accent-foreground" : "text-muted-foreground hover:bg-muted"}`}>{t(l)}</button>))}
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="border-b text-left text-xs text-muted-foreground"><tr><th className="py-2 font-medium">{t("Date")}</th><th className="font-medium">{t("Organisation")}</th><th className="font-medium">{t("Opération")}</th><th className="font-medium">{t("Stockage")}</th><th className="font-medium">{t("Version")}</th><th className="font-medium">{t("Statut")}</th></tr></thead>
            <tbody className="divide-y">{(ops.data ?? []).map((o) => (
              <tr key={o.id}><td className="py-2 text-muted-foreground">{formatDateTime(o.created_at)}</td><td>{o.tenant}</td><td>{o.operation}</td>
                <td><span className="inline-flex items-center gap-1"><Cloud className="size-3.5 text-muted-foreground" />{o.provider}</span></td><td>{o.version ? `v${String(o.version).padStart(6, "0")}` : "—"}</td>
                <td><Badge tone={o.status === "available" ? "green" : o.status === "failed" ? "red" : "amber"}>{o.status}</Badge>{o.error && <div className="max-w-xs truncate text-xs text-destructive" title={o.error}>{o.error}</div>}</td></tr>))}
              {ops.data?.length === 0 && <tr><td colSpan={6} className="py-6 text-center text-muted-foreground">{t("Aucune opération.")}</td></tr>}</tbody>
          </table>
        </div>
      </div>
    </Card>
  );
}


type Browse = {
  bucket: string | null; account_id: string | null; prefix: string; next_token: string | null;
  folders: { prefix: string; name: string; label: string | null }[];
  objects: { key: string; name: string; size: number | null; last_modified: string | null; document: { id: string; title: string } | null }[];
};
const bytes = (n: number | null) => n == null ? "—" : n < 1024 ? `${n} o` : n < 1024 ** 2 ? `${(n / 1024).toFixed(1)} Ko` : n < 1024 ** 3 ? `${(n / 1024 ** 2).toFixed(1)} Mo` : `${(n / 1024 ** 3).toFixed(2)} Go`;

/** Read-only view of the platform bucket, folder by folder, with the organisation / document behind each key. */
function BucketBrowserCard({ provider }: { provider: Code }) {
  const r2cfg = useQuery({ queryKey: ["infra-storage"], queryFn: () => api<Config>("/platform/infrastructure/storage/config") });
  const ov = useQuery({ queryKey: ["infra-providers"], queryFn: () => api<Overview>("/platform/infrastructure/storage/providers") });
  const alt = ov.data?.providers.find((p) => p.code === provider);
  const target = provider === "r2" ? r2cfg.data?.bucket : alt?.settings.bucket ?? alt?.settings.container ?? alt?.settings.share;
  const cfg = { data: { configured: provider === "r2" ? !!r2cfg.data?.configured : !!alt?.configured, bucket: target ?? "", account_id: provider === "r2" ? r2cfg.data?.account_id : "" } };
  const [open, setOpen] = useState(false);
  const [prefix, setPrefix] = useState("");
  const [pages, setPages] = useState<string[]>([]);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  useEffect(() => { setPrefix(""); setPages([]); }, [provider]);
  const q = useQuery({ queryKey: ["infra-browse", provider, prefix, pages.at(-1)], enabled: open && !!cfg.data?.configured,
                       queryFn: () => api<Browse>("/platform/infrastructure/storage/browse", { query: { provider, prefix, token: pages.at(-1) || undefined } }) });
  const go = (p: string) => { setPrefix(p); setPages([]); };
  const crumbs = prefix.split("/").filter(Boolean);
  const download = async (key: string) => {
    setBusyKey(key);
    try {
      const r = await api<{ url: string | null }>("/platform/infrastructure/storage/object", { query: { key, provider } });
      if (!r.url) throw new Error(t("Lien direct indisponible avec un jeton SAS : ajoutez la clé d'accès du compte pour télécharger depuis ici."));
      window.open(r.url, "_blank", "noopener");
    }
    catch (e) { const { toast } = await import("sonner"); toast.error((e as Error).message); } finally { setBusyKey(null); }
  };
  const c = cfg.data;
  const dash = provider === "r2" ? (c?.account_id && c.bucket ? `https://dash.cloudflare.com/${c.account_id}/r2/default/buckets/${c.bucket}` : null)
    : provider === "s3" ? (c.bucket ? `https://s3.console.aws.amazon.com/s3/buckets/${c.bucket}` : null) : alt?.console ?? null;
  const consoleLabel = provider === "r2" ? t("Ouvrir dans Cloudflare") : provider === "s3" ? t("Ouvrir dans AWS") : t("Ouvrir dans Azure");
  return (
    <Card>
      <CardHeader icon={FolderOpen} title={`${t("Contenu du stockage")} · ${t(PROVIDER_META[provider].label)}`}
                  description={c?.configured ? `${t("Parcourez les fichiers rangés dans")} ${c.bucket}, ${t("dossier par dossier, en lecture seule. Chaque fichier indique l'organisation et le document auxquels il appartient ; un lien de téléchargement valable 2 minutes est journalisé.")}` : t("Configurez d'abord ce stockage ci-dessus.")}
                  actions={<div className="flex gap-2">
                    {dash && <a href={dash} target="_blank" rel="noreferrer"><Button size="sm" variant="outline"><ExternalLink className="size-4" /> {consoleLabel}</Button></a>}
                    <Button size="sm" disabled={!c?.configured} onClick={() => setOpen(!open)}><FolderOpen className="size-4" /> {open ? t("Masquer") : t("Parcourir")}</Button>
                  </div>} />
      {open && c?.configured && (
        <div className="border-t">
          <div className="flex flex-wrap items-center gap-1 border-b px-5 py-2 text-sm">
            <button type="button" className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 hover:bg-muted" onClick={() => go("")}><Home className="size-3.5" /> {c.bucket}</button>
            {crumbs.map((part, i) => (
              <span key={i} className="inline-flex items-center gap-1">
                <ChevronRight className="size-3.5 text-muted-foreground" />
                <button type="button" className="max-w-[220px] truncate rounded px-1.5 py-0.5 font-mono text-xs hover:bg-muted" onClick={() => go(crumbs.slice(0, i + 1).join("/") + "/")}>{part}</button>
              </span>))}
            <Button size="sm" variant="ghost" className="ml-auto" aria-label={t("Actualiser")} onClick={() => q.refetch()}><RefreshCw className="size-4" /></Button>
          </div>
          {q.isLoading ? <p className="flex items-center gap-2 px-5 py-6 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" /> {t("Lecture du bucket…")}</p>
            : q.error ? <p className="px-5 py-6 text-sm text-destructive">{(q.error as Error).message}</p> : (
            <div className="max-h-[480px] overflow-auto">
              <table className="w-full text-sm">
                <thead className="sticky top-0 bg-card text-left text-xs text-muted-foreground">
                  <tr><th className="px-5 py-2 font-medium">{t("Nom")}</th><th className="px-3 py-2 font-medium">{t("Appartient à")}</th>
                    <th className="px-3 py-2 text-right font-medium">{t("Taille")}</th><th className="px-3 py-2 font-medium">{t("Modifié")}</th><th className="px-5 py-2" /></tr>
                </thead>
                <tbody className="divide-y">
                  {(q.data?.folders ?? []).map((f) => (
                    <tr key={f.prefix} className="cursor-pointer hover:bg-muted/50" onClick={() => go(f.prefix)}>
                      <td className="px-5 py-2"><span className="inline-flex items-center gap-2"><Folder className="size-4 text-amber-500" /><span className="font-mono text-xs">{f.name}/</span></span></td>
                      <td className="px-3 py-2 text-muted-foreground">{f.label ?? ""}</td><td /><td /><td className="px-5 py-2 text-right"><ChevronRight className="ml-auto size-4 text-muted-foreground" /></td>
                    </tr>))}
                  {(q.data?.objects ?? []).map((o) => (
                    <tr key={o.key}>
                      <td className="max-w-[340px] px-5 py-2"><span className="inline-flex min-w-0 items-center gap-2"><FileText className="size-4 shrink-0 text-sky-600" /><span className="truncate font-mono text-xs" title={o.key}>{o.name}</span></span></td>
                      <td className="px-3 py-2">{o.document ? <Link to={`/documents/${o.document.id}`} className="text-primary hover:underline">{o.document.title}</Link> : <span className="text-muted-foreground">—</span>}</td>
                      <td className="px-3 py-2 text-right tabular-nums text-muted-foreground">{bytes(o.size)}</td>
                      <td className="px-3 py-2 text-muted-foreground">{o.last_modified ? formatDateTime(o.last_modified) : "—"}</td>
                      <td className="px-5 py-2 text-right"><Button size="sm" variant="ghost" aria-label={t("Télécharger")} loading={busyKey === o.key} onClick={() => download(o.key)}><Download className="size-4" /></Button></td>
                    </tr>))}
                  {q.data && !q.data.folders.length && !q.data.objects.length && <tr><td colSpan={5} className="px-5 py-6 text-muted-foreground">{t("Ce dossier est vide.")}</td></tr>}
                </tbody>
              </table>
            </div>)}
          {(q.data?.next_token || pages.length > 0) && (
            <div className="flex justify-end gap-2 border-t px-5 py-2">
              <Button size="sm" variant="outline" disabled={!pages.length} onClick={() => setPages(pages.slice(0, -1))}>{t("Précédent")}</Button>
              <Button size="sm" variant="outline" disabled={!q.data?.next_token} onClick={() => setPages([...pages, q.data!.next_token!])}>{t("Suivant")}</Button>
            </div>)}
        </div>)}
    </Card>
  );
}
