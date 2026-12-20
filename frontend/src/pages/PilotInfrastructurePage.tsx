import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, CheckCircle2, Cloud, Database, KeyRound, Power, PowerOff, RefreshCw, Save, ScanSearch, XCircle } from "lucide-react";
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
  return (
    <div className="space-y-6">
      <PageHeader title={t("Infrastructure & stockage")} description={t("État de la base de données et stockage des documents (Cloudflare R2). Réservé aux administrateurs de la plateforme.")} />
      <div className="grid gap-6 xl:grid-cols-[1fr_1.4fr]">
        <DatabaseCard />
        <StorageCard />
      </div>
      <OperationsCard />
    </div>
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
  const keys = [["infra-storage"], ["infra-ops"]];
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
