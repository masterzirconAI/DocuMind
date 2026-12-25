import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, CircleDot, FolderOpen, HardDrive, Pencil, PlugZap, Plus, Server, ShieldCheck, Trash2, XCircle } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { Badge, Button, Card, Field, Input, PageHeader } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";
import { AwsMark, AzureMark, CloudflareMark } from "@/features/storage/StorageLogos";
import { cn, formatDateTime } from "@/utils/format";
import { confirm } from "@/components/ui/confirm";

type Provider = "r2" | "s3" | "azure_blob" | "azure_files";
type Profile = { id: string; name: string; provider: Provider; provider_label: string; settings: Record<string, string>; secret_hint: string | null;
                 secret_fields: string[]; is_active: boolean; last_test_status: string | null; last_test_at: string | null; last_test_detail: string | null;
                 last_test_latency_ms: number | null; tested: boolean; documents: number };
type Overview = { platform: { label: string; documents: number }; active_profile_id: string | null; profiles: Profile[] };

const META: Record<Provider, { label: string; blurb: string; Mark: (p: { className?: string }) => React.ReactElement; tint: string }> = {
  r2: { label: "Cloudflare R2", blurb: "Compatible S3, sans frais de sortie.", Mark: CloudflareMark, tint: "from-orange-50 to-amber-50" },
  s3: { label: "Amazon S3", blurb: "Bucket AWS ou service compatible S3.", Mark: AwsMark, tint: "from-amber-50 to-slate-50" },
  azure_blob: { label: "Azure Blob Storage", blurb: "Conteneur de stockage objet Azure.", Mark: AzureMark, tint: "from-sky-50 to-blue-50" },
  azure_files: { label: "Azure Files", blurb: "Partage de fichiers (file share) Azure.", Mark: AzureMark, tint: "from-cyan-50 to-sky-50" },
};

type FieldDef = { key: string; label: string; secret?: boolean; placeholder?: string; hint?: string; optional?: boolean };
const FIELDS: Record<Provider, FieldDef[]> = {
  r2: [
    { key: "account_id", label: "ID du compte Cloudflare", placeholder: "a1b2c3d4e5f6…" },
    { key: "bucket", label: "Bucket", placeholder: "ged-documents" },
    { key: "access_key_id", label: "Access Key ID", secret: true },
    { key: "secret_access_key", label: "Secret Access Key", secret: true },
    { key: "endpoint_url", label: "Point de terminaison", optional: true, placeholder: "https://<compte>.r2.cloudflarestorage.com", hint: "Déduit de l'ID du compte si vide (juridiction UE : https://<compte>.eu.r2.cloudflarestorage.com)." },
  ],
  s3: [
    { key: "region", label: "Région", placeholder: "eu-west-3" },
    { key: "bucket", label: "Bucket", placeholder: "ged-documents" },
    { key: "access_key_id", label: "Access Key ID", secret: true },
    { key: "secret_access_key", label: "Secret Access Key", secret: true },
    { key: "endpoint_url", label: "Point de terminaison", optional: true, placeholder: "https://s3.example.com", hint: "Uniquement pour un service compatible S3 (OVH, Scaleway, MinIO…)." },
  ],
  azure_blob: [
    { key: "account_name", label: "Compte de stockage", placeholder: "acmestorage" },
    { key: "container", label: "Conteneur", placeholder: "ged" },
    { key: "account_key", label: "Clé du compte", secret: true, optional: true, hint: "Recommandé : permet des liens de téléchargement temporaires." },
    { key: "sas_token", label: "Ou jeton SAS", secret: true, optional: true },
    { key: "endpoint_suffix", label: "Suffixe du point de terminaison", optional: true, placeholder: "core.windows.net" },
  ],
  azure_files: [
    { key: "account_name", label: "Compte de stockage", placeholder: "acmestorage" },
    { key: "share", label: "Partage de fichiers", placeholder: "ged" },
    { key: "account_key", label: "Clé du compte", secret: true, optional: true, hint: "Recommandé : permet des liens de téléchargement temporaires." },
    { key: "sas_token", label: "Ou jeton SAS", secret: true, optional: true },
    { key: "endpoint_suffix", label: "Suffixe du point de terminaison", optional: true, placeholder: "core.windows.net" },
  ],
};
const ERRORS: Record<string, string> = {
  missing_field: "Un champ obligatoire est vide.", invalid_bucket: "Nom de bucket invalide (minuscules, chiffres, points et tirets).",
  invalid_account: "Le nom du compte Azure fait 3 à 24 minuscules ou chiffres.", invalid_endpoint: "Le point de terminaison doit commencer par https://.",
  profile_not_tested: "Testez d'abord ce stockage avec succès.", profile_active: "Ce stockage reçoit les nouveaux documents : choisissez-en un autre d'abord.",
  profile_in_use: "Des documents sont stockés ici : vous pouvez ne plus l'utiliser, mais pas le supprimer.",
};
const errMsg = (e: unknown) => ERRORS[(e as { code?: string }).code ?? ""] ?? (e as Error).message;

export default function StorageSettingsPage() {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["tenant-storage"], queryFn: () => api<Overview>("/tenant/storage") });
  const [editing, setEditing] = useState<{ provider: Provider; profile?: Profile } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["tenant-storage"] });

  const run = async (id: string, fn: () => Promise<unknown>, ok?: string) => {
    setBusy(id);
    try { await fn(); if (ok) toast.success(ok); await refresh(); } catch (e) { toast.error(errMsg(e)); } finally { setBusy(null); }
  };
  const test = (p: Profile) => run(`t-${p.id}`, async () => {
    const r = await api<{ status: string; detail: string; latency_ms: number }>(`/tenant/storage/profiles/${p.id}/test`, { method: "POST" });
    if (r.status === "CONNECTED") toast.success(`Connexion réussie (${r.latency_ms} ms) : lecture et écriture vérifiées`); else toast.error(r.detail);
  });
  const choose = (id: string | null, label: string) => run(`c-${id}`, () => api("/tenant/storage/choice", { method: "POST", body: { profile_id: id } }),
    `Les nouveaux documents iront dans : ${label}`);

  if (!data) return null;
  const active = data.active_profile_id;
  return (
    <>
      <PageHeader title="Stockage des fichiers" icon={HardDrive}
                  description="Choisissez où sont conservés les nouveaux documents de votre organisation. Les documents existants restent là où ils ont été déposés, et toujours accessibles." />

      <div className="mb-6 grid items-start gap-4 lg:grid-cols-[1.2fr_1fr]">
        <ChoiceCard selected={!active} title="Stockage de la plateforme" subtitle={data.platform.label} documents={data.platform.documents}
                    icon={<span className="flex size-11 items-center justify-center rounded-xl gradient-brand text-white shadow-glow"><Server className="size-5" /></span>}
                    note="Géré par l'équipe Doctasens AI : aucune configuration à faire."
                    action={active ? <Button variant="outline" loading={busy === "c-null"} onClick={() => choose(null, "le stockage de la plateforme")}>Utiliser ce stockage</Button> : null} />
        <Card className="p-5">
          <div className="flex items-center gap-2 text-sm font-semibold"><ShieldCheck className="size-4 text-primary" /> Comment ça marche</div>
          <ol className="mt-3 space-y-2 text-[13px] text-muted-foreground">
            <li className="flex gap-2"><span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-primary/10 text-[11px] font-semibold text-primary">1</span>Ajoutez votre compte (R2, S3, Azure Blob ou Azure Files). Les clés sont chiffrées et ne sont jamais réaffichées.</li>
            <li className="flex gap-2"><span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-primary/10 text-[11px] font-semibold text-primary">2</span>Lancez le test : il lit, écrit puis efface un petit fichier technique.</li>
            <li className="flex gap-2"><span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-primary/10 text-[11px] font-semibold text-primary">3</span>Choisissez-le : les nouveaux dépôts y sont rangés par service et par document, chaque fichier vérifié par empreinte SHA-256.</li>
          </ol>
        </Card>
      </div>

      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-[15px] font-semibold tracking-tight">Vos stockages</h2>
      </div>
      {data.profiles.length > 0 && (
        <div className="mb-6 grid gap-4 lg:grid-cols-2">
          {data.profiles.map((p) => {
            const M = META[p.provider];
            const target = p.settings.bucket ?? p.settings.container ?? p.settings.share;
            return (
              <ChoiceCard key={p.id} selected={p.is_active} title={p.name} subtitle={`${M.label} · ${p.settings.account_name ?? p.settings.region ?? p.settings.account_id ?? ""} / ${target}`}
                          documents={p.documents}
                          icon={<span className={cn("flex size-11 items-center justify-center rounded-xl border bg-gradient-to-br shadow-sm", M.tint)}><M.Mark className="size-7" /></span>}
                          note={p.last_test_at ? (
                            <span className={cn("inline-flex items-center gap-1.5", p.tested ? "text-emerald-700" : "text-red-700")}>
                              {p.tested ? <CheckCircle2 className="size-3.5" /> : <XCircle className="size-3.5" />}
                              {p.tested ? `Testé le ${formatDateTime(p.last_test_at)}${p.last_test_latency_ms != null ? ` · ${p.last_test_latency_ms} ms` : ""}` : (p.last_test_status === "CONNECTED" ? "Configuration modifiée : à retester" : p.last_test_detail || "Test échoué")}
                            </span>) : <span className="text-amber-700">Jamais testé</span>}
                          action={
                            <div className="flex flex-wrap gap-1.5">
                              <Button size="sm" variant="outline" loading={busy === `t-${p.id}`} onClick={() => test(p)}><PlugZap className="size-4" /> Tester</Button>
                              {!p.is_active && <Button size="sm" disabled={!p.tested} loading={busy === `c-${p.id}`} onClick={() => choose(p.id, p.name)} title={p.tested ? undefined : "Testez d'abord"}>Utiliser ce stockage</Button>}
                              <Button size="sm" variant="ghost" aria-label="Modifier" onClick={() => setEditing({ provider: p.provider, profile: p })}><Pencil className="size-4" /></Button>
                              {!p.is_active && <Button size="sm" variant="ghost" aria-label="Supprimer" onClick={async () => (await confirm(`Supprimer « ${p.name} » ?`)) &&
                                run(`d-${p.id}`, () => api(`/tenant/storage/profiles/${p.id}`, { method: "DELETE" }), "Stockage supprimé")}><Trash2 className="size-4 text-destructive" /></Button>}
                            </div>} />
            );
          })}
        </div>
      )}

      <div className="mb-3 text-[13px] font-medium text-muted-foreground">Ajouter un stockage</div>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4" data-testid="storage-providers">
        {(Object.keys(META) as Provider[]).map((k) => {
          const M = META[k];
          return (
            <button key={k} type="button" onClick={() => setEditing({ provider: k })}
                    className="group flex items-center gap-3 rounded-2xl border border-dashed border-border bg-card/60 p-4 text-left transition hover:-translate-y-0.5 hover:border-primary/40 hover:bg-card hover:shadow-soft">
              <span className={cn("flex size-11 shrink-0 items-center justify-center rounded-xl border bg-gradient-to-br", M.tint)}><M.Mark className="size-7" /></span>
              <span className="min-w-0 flex-1"><span className="block text-sm font-semibold">{M.label}</span><span className="block text-xs text-muted-foreground">{M.blurb}</span></span>
              <Plus className="size-4 text-muted-foreground transition group-hover:text-primary" />
            </button>
          );
        })}
      </div>

      {editing && <ProfileDialog provider={editing.provider} profile={editing.profile} onClose={() => setEditing(null)} onSaved={refresh} />}
    </>
  );
}

function ChoiceCard({ selected, title, subtitle, documents, icon, note, action }: {
  selected: boolean; title: string; subtitle: string; documents: number; icon: React.ReactNode; note?: React.ReactNode; action?: React.ReactNode;
}) {
  return (
    <div className={cn("relative rounded-2xl border bg-card p-5 shadow-soft transition", selected ? "border-primary/50 ring-4 ring-primary/10" : "border-border/80")}>
      <div className="flex items-start gap-4">
        {icon}
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2"><span className="truncate font-semibold">{title}</span>
            {selected && <Badge tone="green"><CircleDot className="size-3" /> Reçoit les nouveaux documents</Badge>}</div>
          <div className="mt-0.5 truncate text-[13px] text-muted-foreground">{subtitle}</div>
          <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
            <span className="inline-flex items-center gap-1"><FolderOpen className="size-3.5" /> {documents} document(s)</span>
            {note && <span>{note}</span>}
          </div>
        </div>
      </div>
      {action && <div className="mt-4 flex justify-end">{action}</div>}
    </div>
  );
}

function ProfileDialog({ provider, profile, onClose, onSaved }: { provider: Provider; profile?: Profile; onClose: () => void; onSaved: () => void }) {
  const fields = FIELDS[provider];
  const M = META[provider];
  const [name, setName] = useState(profile?.name ?? M.label);
  const [values, setValues] = useState<Record<string, string>>(() => Object.fromEntries(fields.filter((f) => !f.secret).map((f) => [f.key, profile?.settings[f.key] ?? ""])));
  const [busy, setBusy] = useState(false);
  const stored = useMemo(() => new Set(profile?.secret_fields ?? []), [profile]);

  const save = async () => {
    setBusy(true);
    const settings = Object.fromEntries(fields.filter((f) => !f.secret).map((f) => [f.key, values[f.key] ?? ""]));
    const secrets = Object.fromEntries(fields.filter((f) => f.secret && values[f.key]).map((f) => [f.key, values[f.key]]));
    try {
      if (profile) await api(`/tenant/storage/profiles/${profile.id}`, { method: "PATCH", body: { name, settings, secrets } });
      else await api("/tenant/storage/profiles", { method: "POST", body: { name, provider, settings, secrets } });
      toast.success(profile ? "Stockage modifié : relancez le test" : "Stockage ajouté : lancez le test pour pouvoir l'utiliser");
      onSaved(); onClose();
    } catch (e) { toast.error(errMsg(e)); } finally { setBusy(false); }
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} size="lg" title={profile ? `Modifier « ${profile.name} »` : `Ajouter ${M.label}`}
            description="Les clés sont chiffrées en base et ne sont jamais réaffichées. Laissez un champ secret vide pour conserver la valeur enregistrée."
            footer={<><Button variant="outline" onClick={onClose}>Annuler</Button><Button loading={busy} onClick={save}>Enregistrer</Button></>}>
      <div className="mb-4 flex items-center gap-3 rounded-xl border bg-muted/30 p-3">
        <span className={cn("flex size-10 items-center justify-center rounded-xl border bg-gradient-to-br", M.tint)}><M.Mark className="size-6" /></span>
        <div className="text-sm"><div className="font-semibold">{M.label}</div><div className="text-xs text-muted-foreground">{M.blurb}</div></div>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="sm:col-span-2"><Field label="Nom affiché"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field></div>
        {fields.map((f) => (
          <div key={f.key} className={f.key === "endpoint_url" ? "sm:col-span-2" : ""}>
            <Field label={`${f.label}${f.optional ? " (facultatif)" : ""}`} hint={f.secret && stored.has(f.key) ? "Enregistré. Laissez vide pour le conserver." : f.hint}>
              <Input type={f.secret ? "password" : "text"} autoComplete={f.secret ? "new-password" : "off"} value={values[f.key] ?? ""}
                     placeholder={f.secret && stored.has(f.key) ? "••••••••" : f.placeholder} onChange={(e) => setValues({ ...values, [f.key]: e.target.value })} />
            </Field>
          </div>
        ))}
      </div>
    </Dialog>
  );
}
