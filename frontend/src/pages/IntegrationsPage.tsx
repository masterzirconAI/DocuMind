import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Cloud, Copy, FolderInput, HardDrive, KeyRound, Mail, Play, Plug, Plus, Server, Share2, Trash2, Webhook, CheckCircle2, AlertCircle, Settings2, FolderTree, FileSignature } from "lucide-react";
import { toast } from "sonner";
import { DocuSignCard } from "@/features/signatures/DocuSignCard";
import { api } from "@/api/client";
import { act } from "@/lib/act";
import { useDocumentTypes, useFolders, useObjectTypes } from "@/hooks/queries";
import { useCan } from "@/stores/session";
import { cn, formatDateTime, timeAgo } from "@/utils/format";
import { Badge, Button, Card, CardHeader, EmptyState, Field, FormSection, Input, PageHeader, Select, StatCard, SwitchField, Tabs, Textarea } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";
import { confirm } from "@/components/ui/confirm";

type Key = { id: string; name: string; prefix: string; scopes: string[]; status: string; expires_at: string | null; last_used_at: string | null; key?: string | null };
type Hook = { id: string; url: string; description: string | null; events: string[]; is_active: boolean; last_status: string | null; last_delivery_at: string | null; secret?: string };
type Conn = { id: string; name: string; kind: string; kind_label: string; config: Record<string, unknown>; secrets_set: Record<string, boolean>; target_folder_id: string | null;
              document_type_id: string | null; tags: string[]; poll_minutes: number; is_active: boolean; last_run_at: string | null; last_status: string | null; last_error: string | null; last_imported: number };
type Kinds = Record<string, { label: string; config: string[]; secrets: string[]; enabled?: boolean; records?: boolean }>;
const LABELS: Record<string, string> = {
  host: "Serveur", port: "Port", username: "Identifiant", mailbox: "Dossier IMAP", use_ssl: "SSL", allowed_senders: "Expéditeurs / domaines autorisés (séparés par des virgules)",
  mark_seen: "Marquer comme lu", require_review: "Pré-classer et attendre la validation",
  keep_email: "Classer aussi l'e-mail (pièces jointes rattachées, liens vidéo notés)", folder_by: "Ranger dans des sous-dossiers", password: "Mot de passe", azure_tenant_id: "Tenant Azure", client_id: "Client ID",
  drive_id: "Drive ID", folder_path: "Dossier", client_secret: "Secret client", path: "Chemin (sous la racine autorisée)",
  bucket: "Bucket", region: "Région (ex. eu-west-3)", prefix: "Préfixe (dossier)", endpoint: "Endpoint compatible S3 (optionnel, https://…)",
  access_key_id: "Access key ID", secret_access_key: "Secret access key", account: "Compte de stockage", container: "Conteneur",
  sas_token: "Jeton SAS (lecture + liste)", folder_id: "ID du dossier Google Drive", service_account_json: "Clé JSON du compte de service",
  move_to: "Déplacer après import vers (optionnel)", host_key_fingerprint: "Empreinte de la clé du serveur (SHA256:…)",
  private_key: "Clé privée SSH (optionnel)", passphrase: "Phrase de passe de la clé (optionnel)",
  user: "Utilisateur (adresse Microsoft 365)", site_url: "Adresse du site (https://….sharepoint.com/sites/…)", library: "Bibliothèque (ex. Documents)",
  list_name: "Nom de la liste", object_type_id: "Référentiel de destination", mapping: "Correspondance des champs (JSON, ex. {\"code\": \"Reference\", \"name\": \"Title\"})",
  mail_folder: "Dossier (ex. inbox)", url: "Adresse de l'API (https://…)", items_path: "Chemin de la liste dans la réponse (ex. data.items)",
  file_url_field: "Champ de l'URL du fichier", file_name_field: "Champ du nom du fichier", auth_header: "En-tête d'authentification (ex. Authorization: Bearer …)",
};
const KIND_LABELS: Record<string, Record<string, string>> = {
  sftp: { path: "Dossier distant (ex. /depot)", password: "Mot de passe (ou clé privée ci-contre)" },
};
const label = (kind: string | undefined, f: string) => (kind && KIND_LABELS[kind]?.[f]) ?? LABELS[f] ?? f;
const MULTILINE = new Set(["service_account_json", "private_key"]);
const HELP: Record<string, string> = {
  s3: "Créez une clé d'accès en lecture seule limitée au bucket (s3:ListBucket, s3:GetObject). Chaque version d'un objet est importée une seule fois.",
  azure_blob: "Générez un SAS de conteneur avec les seules permissions Lecture et Liste, et une date d'expiration.",
  google_drive: "Créez un compte de service, téléchargez sa clé JSON, puis partagez le dossier Drive avec l'adresse du compte. Les Google Docs sont importés en PDF.",
  sftp: "L'empreinte est obligatoire : obtenez-la avec « ssh-keyscan serveur | ssh-keygen -lf - ». Une clé serveur différente bloque l'import.",
  onedrive: "Application Entra ID avec la permission d'application Files.Read.All (consentement administrateur). Indiquez l'adresse de la personne et, si besoin, un dossier.",
  sharepoint_library: "Permission d'application Sites.Read.All. Donnez l'adresse du site et le nom de la bibliothèque : l'identifiant du drive est retrouvé automatiquement.",
  sharepoint_list: "Chaque ligne de la liste devient une fiche du référentiel choisi (créée ou mise à jour par sa référence). Indiquez quelles colonnes alimentent la référence, le nom et les attributs.",
  outlook: "Permission d'application Mail.Read. Les pièces jointes des messages du dossier sont importées ; filtrez par expéditeur ou domaine si besoin.",
  http_files: "L'API doit répondre en JSON sur HTTPS ; chaque élément porte l'URL du fichier. Les adresses privées ou locales sont refusées.",
  http_records: "L'API doit répondre en JSON sur HTTPS ; chaque élément devient une fiche du référentiel (créée ou mise à jour par sa référence).",
};
const BOOL = new Set(["use_ssl", "mark_seen", "require_review", "keep_email"]);
const KIND_ICON: Record<string, typeof Mail> = { imap: Mail, sharepoint: Share2, watched_folder: FolderInput, s3: Cloud, azure_blob: Cloud, google_drive: HardDrive, sftp: Server, onedrive: Cloud, sharepoint_library: Share2, sharepoint_list: Share2, outlook: Mail, http_files: Cloud, http_records: Cloud };
const KIND_TINT: Record<string, string> = { imap: "from-blue-500 to-indigo-600", sharepoint: "from-teal-500 to-cyan-600", watched_folder: "from-amber-500 to-orange-600",
  s3: "from-orange-500 to-amber-600", azure_blob: "from-sky-500 to-blue-600", google_drive: "from-emerald-500 to-green-600", sftp: "from-slate-500 to-slate-700" };

export default function IntegrationsPage() {
  const can = useCan();
  const qc = useQueryClient();
  const { data: keys = [] } = useQuery({ queryKey: ["api-keys"], queryFn: () => api<Key[]>("/integrations/api-keys") });
  const { data: hooks = [] } = useQuery({ queryKey: ["webhooks"], queryFn: () => api<Hook[]>("/integrations/webhooks") });
  const { data: events = {} } = useQuery({ queryKey: ["webhook-events"], queryFn: () => api<Record<string, string>>("/integrations/webhooks/events") });
  const { data: conns = [] } = useQuery({ queryKey: ["connectors"], queryFn: () => api<Conn[]>("/integrations/connectors") });
  const { data: kinds = {} } = useQuery({ queryKey: ["connector-kinds"], queryFn: () => api<Kinds>("/integrations/connectors/kinds") });
  const { data: objectTypes = [] } = useObjectTypes();
  const { data: folders = [] } = useFolders();
  const { data: types = [] } = useDocumentTypes();
  const [secret, setSecret] = useState<{ title: string; value: string } | null>(null);
  const [keyForm, setKeyForm] = useState<{ name: string; scopes: string } | null>(null);
  const [hookForm, setHookForm] = useState<{ url: string; description: string; events: string[] } | null>(null);
  const [conn, setConn] = useState<(Partial<Conn> & { secrets?: Record<string, string> }) | null>(null);
  const admin = can("connector:administer") || can("tenant_settings:administer");

  const createKey = () => keyForm && act(() => api<Key>("/integrations/api-keys", { method: "POST", body: { name: keyForm.name, scopes: keyForm.scopes.split(",").map((s) => s.trim()).filter(Boolean) } }),
                                          { qc, keys: [["api-keys"]] }).then((k) => { if (k?.key) { setSecret({ title: "Clé API — copiez-la maintenant, elle ne sera plus affichée", value: k.key }); setKeyForm(null); } });
  const createHook = () => hookForm && act(() => api<Hook>("/integrations/webhooks", { method: "POST", body: hookForm }), { qc, keys: [["webhooks"]] })
    .then((h) => { if (h) { setHookForm(null); if (h.secret) setSecret({ title: "Secret de signature du webhook", value: h.secret }); } });
  const saveConn = () => conn && act(() => api(conn.id ? `/integrations/connectors/${conn.id}` : "/integrations/connectors", {
    method: conn.id ? "PUT" : "POST",
    body: { name: conn.name, kind: conn.kind, config: conn.config ?? {}, secrets: conn.secrets ?? {}, target_folder_id: conn.target_folder_id || null,
            document_type_id: conn.document_type_id || null, tags: conn.tags ?? [], poll_minutes: conn.poll_minutes ?? 15, is_active: conn.is_active ?? true },
  }), { ok: "Connecteur enregistré", qc, keys: [["connectors"]] }).then((r) => r && setConn(null));
  const k = conn?.kind ? kinds[conn.kind] : undefined;
  const [tab, setTab] = useState<"connectors" | "keys" | "hooks" | "esign">("connectors");
  const failing = conns.filter((c) => c.last_status === "error").length + hooks.filter((h) => h.last_status === "failed").length;

  return (
    <div className="space-y-5">
      <PageHeader title="Intégrations" description="Connecteurs d'import (boîte e-mail, SharePoint, dossier surveillé), API et webhooks." />
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Connecteurs actifs" value={conns.filter((c) => c.is_active).length} icon={Plug} tone="violet" hint={`${conns.length} au total`} />
        <StatCard label="Documents importés" value={conns.reduce((n, c) => n + (c.last_imported || 0), 0)} icon={FolderInput} tone="blue" hint="Au dernier passage de chaque connecteur" />
        <StatCard label="Clés API actives" value={keys.filter((x) => x.status === "active").length} icon={KeyRound} tone="cyan" hint={`${hooks.length} webhook(s)`} />
        <StatCard label="En erreur" value={failing} icon={AlertCircle} tone={failing ? "rose" : "emerald"} hint={failing ? "À vérifier" : "Tout fonctionne"} />
      </div>
      <Tabs value={tab} onChange={setTab} items={[{ value: "connectors", label: "Connecteurs d'import", icon: Plug, count: conns.length },
                                                  { value: "keys", label: "Clés API", icon: KeyRound, count: keys.length }, { value: "hooks", label: "Webhooks", icon: Webhook, count: hooks.length },
                                                  ...(admin ? [{ value: "esign" as const, label: "Signature électronique", icon: FileSignature }] : [])]} />
      {tab === "connectors" && <Card>
        <CardHeader title="Connecteurs d'import" description="La boîte e-mail par défaut : les mails d'expéditeurs autorisés sont importés, lus en OCR, pré-classés et attendent la validation."
                    actions={admin && <Button size="sm" onClick={() => setConn({ kind: "imap", name: "Boîte de réception", config: { port: 993, use_ssl: true, mailbox: "INBOX", mark_seen: true, require_review: true, keep_email: true, folder_by: "sender_month" }, poll_minutes: 15, is_active: true, tags: [] })}><Plus /> Ajouter</Button>} />
        <div className="divide-y divide-border/60">{conns.map((c) => {
          const Icon = KIND_ICON[c.kind] ?? Plug;
          return (
          <div key={c.id} className="flex flex-wrap items-center gap-3 px-5 py-3.5 text-sm">
            <span className={cn("flex size-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br text-white shadow-sm", KIND_TINT[c.kind] ?? "from-primary to-violet-600")}><Icon className="size-5" /></span>
            <div className="min-w-0 flex-1"><div className="font-medium">{c.name} <span className="font-normal text-muted-foreground">· {c.kind_label}</span></div>
              <div className="flex flex-wrap gap-x-3 text-xs text-muted-foreground">
                <span>{c.last_run_at ? `Dernier passage ${timeAgo(c.last_run_at)} · ${c.last_imported} importé(s)` : "Jamais exécuté"}</span>
                <span>toutes les {c.poll_minutes} min</span>
                {c.last_error && <span className="text-destructive">{c.last_error}</span>}</div></div>
            <Badge tone={c.last_status === "error" ? "red" : c.is_active ? "green" : "neutral"}>{c.last_status === "error" ? <><AlertCircle className="size-3" /> Erreur</> : c.is_active ? <><CheckCircle2 className="size-3" /> Actif</> : "Inactif"}</Badge>
            {admin && <>
              <Button size="sm" variant="ghost" onClick={() => act(() => api(`/integrations/connectors/${c.id}/run`, { method: "POST" }), { ok: "Exécution terminée", qc, keys: [["connectors"]] })}><Play /> Lancer</Button>
              <Button size="sm" variant="outline" onClick={() => setConn({ ...c, secrets: {} })}>Modifier</Button>
              <Button size="icon" variant="ghost" aria-label="Supprimer" onClick={async () => (await confirm(`Supprimer le connecteur « ${c.name} » ?`)) && act(() => api(`/integrations/connectors/${c.id}`, { method: "DELETE" }), { qc, keys: [["connectors"]] })}><Trash2 /></Button></>}
          </div>); })}
          {!conns.length && <EmptyState icon={Plug} title="Aucun connecteur" description="Importez automatiquement les documents d'une boîte e-mail, de SharePoint, d'un stockage cloud ou d'un serveur SFTP." />}</div>
      </Card>}
      {tab === "keys" && <Card>
        <CardHeader title="Clés API" description="Accès programmatique (en-tête Authorization: Bearer dmk_… ou X-API-Key)."
                    actions={<><a href="/api-rest" target="_blank" rel="noreferrer"><Button size="sm" variant="outline">Documentation de l'API</Button></a>
                      {admin && <Button size="sm" onClick={() => setKeyForm({ name: "", scopes: "document:read,document:create,document:update,business_object:read,business_object:create,business_object:update" })}><KeyRound /> Nouvelle clé</Button>}</>} />
        <div className="divide-y">{keys.map((x) => (
          <div key={x.id} className="flex flex-wrap items-center gap-3 px-5 py-3 text-sm">
            <div className="min-w-0 flex-1"><div className="font-medium">{x.name} <code className="text-xs text-muted-foreground">{x.prefix}…</code></div>
              <div className="text-xs text-muted-foreground">{x.scopes.join(", ")} · {x.last_used_at ? `utilisée ${timeAgo(x.last_used_at)}` : "jamais utilisée"}{x.expires_at ? ` · expire le ${formatDateTime(x.expires_at)}` : ""}</div></div>
            <Badge tone={x.status === "active" ? "green" : "neutral"}>{x.status}</Badge>
            {admin && x.status === "active" && <Button size="sm" variant="outline" onClick={() => act(() => api(`/integrations/api-keys/${x.id}/revoke`, { method: "POST" }), { ok: "Clé révoquée", qc, keys: [["api-keys"]] })}>Révoquer</Button>}
          </div>))}{!keys.length && <EmptyState icon={KeyRound} title="Aucune clé API" description="Créez une clé pour connecter un logiciel tiers à vos documents, avec des permissions limitées." />}</div>
      </Card>}
      {tab === "esign" && admin && <DocuSignCard />}
      {tab === "hooks" && <Card>
        <CardHeader title="Webhooks" description="Notifications HTTP signées (HMAC) vers vos systèmes." actions={admin && <Button size="sm" onClick={() => setHookForm({ url: "https://", description: "", events: ["document.published"] })}><Webhook /> Nouveau webhook</Button>} />
        <div className="divide-y">{hooks.map((h) => (
          <div key={h.id} className="flex flex-wrap items-center gap-3 px-5 py-3 text-sm">
            <div className="min-w-0 flex-1"><div className="truncate font-medium">{h.url}</div><div className="text-xs text-muted-foreground">{h.events.join(", ")}{h.last_delivery_at ? ` · dernier envoi ${timeAgo(h.last_delivery_at)}` : ""}</div></div>
            <Badge tone={h.last_status === "failed" ? "red" : "green"}>{h.last_status ?? "—"}</Badge>
            {admin && <>
              <Button size="sm" variant="ghost" onClick={() => act(() => api(`/integrations/webhooks/${h.id}/test`, { method: "POST" }), { ok: "Événement de test envoyé", qc, keys: [["webhooks"]] })}>Tester</Button>
              <Button size="icon" variant="ghost" aria-label="Supprimer" onClick={async () => (await confirm("Supprimer ce webhook ?")) && act(() => api(`/integrations/webhooks/${h.id}`, { method: "DELETE" }), { qc, keys: [["webhooks"]] })}><Trash2 /></Button></>}
          </div>))}{!hooks.length && <EmptyState icon={Webhook} title="Aucun webhook" description="Prévenez vos systèmes en temps réel (document publié, validé, partagé…) par des appels HTTP signés." />}</div>
      </Card>}

      <Dialog open={!!keyForm} onOpenChange={(o) => !o && setKeyForm(null)} title="Nouvelle clé API" footer={<Button onClick={createKey} disabled={!keyForm?.name}>Créer</Button>}>
        {keyForm && <div className="space-y-3"><Field label="Nom"><Input value={keyForm.name} onChange={(e) => setKeyForm({ ...keyForm, name: e.target.value })} /></Field>
          <Field label="Permissions (séparées par des virgules)" hint="Ex. : document:read, document:create"><Input value={keyForm.scopes} onChange={(e) => setKeyForm({ ...keyForm, scopes: e.target.value })} /></Field></div>}
      </Dialog>
      <Dialog open={!!hookForm} onOpenChange={(o) => !o && setHookForm(null)} title="Nouveau webhook" footer={<Button onClick={createHook} disabled={!hookForm?.url || !hookForm.events.length}>Créer</Button>}>
        {hookForm && <div className="space-y-3"><Field label="URL"><Input value={hookForm.url} onChange={(e) => setHookForm({ ...hookForm, url: e.target.value })} /></Field>
          <Field label="Description"><Input value={hookForm.description} onChange={(e) => setHookForm({ ...hookForm, description: e.target.value })} /></Field>
          <Field label="Événements"><div className="grid max-h-56 gap-1 overflow-y-auto rounded-md border p-2 sm:grid-cols-2">{Object.entries(events).map(([e, l]) => (
            <label key={e} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={hookForm.events.includes(e)} onChange={() => setHookForm({ ...hookForm, events: hookForm.events.includes(e) ? hookForm.events.filter((x) => x !== e) : [...hookForm.events, e] })} />{l}</label>))}</div></Field></div>}
      </Dialog>
      <Dialog open={!!conn} onOpenChange={(o) => !o && setConn(null)} title={conn?.id ? "Modifier le connecteur" : "Nouveau connecteur"} size="xl"
              footer={<><Button variant="outline" onClick={() => setConn(null)}>Annuler</Button><Button onClick={saveConn} disabled={!conn?.name}>Enregistrer</Button></>}>
        {conn && (
          <div className="space-y-6">
            <FormSection title="Général" icon={Settings2}>
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="Nom" required><Input value={conn.name ?? ""} onChange={(e) => setConn({ ...conn, name: e.target.value })} /></Field>
                <Field label="Type"><Select value={conn.kind} disabled={!!conn.id} onChange={(e) => setConn({ ...conn, kind: e.target.value, config: {} })}>{Object.entries(kinds).map(([k2, v]) => <option key={k2} value={k2} disabled={v.enabled === false}>{v.label}{v.enabled === false ? " — non activé par le Pilote" : ""}</option>)}</Select></Field>
              </div>
              {conn.kind && HELP[conn.kind] && <p className="rounded-lg border border-primary/20 bg-primary/[0.04] p-3 text-xs text-muted-foreground">{HELP[conn.kind]}</p>}
            </FormSection>
            {!!k?.config.length && (
              <FormSection title="Connexion" icon={Plug}>
                <div className="grid gap-4 sm:grid-cols-2">
                  {k.config.map((f) => f === "object_type_id" ? (
                    <Field key={f} label={label(conn.kind, f)}><Select value={String(conn.config?.[f] ?? "")} onChange={(e) => setConn({ ...conn, config: { ...conn.config, [f]: e.target.value } })}>
                      <option value="">Choisir…</option>{objectTypes.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</Select></Field>
                  ) : f === "mapping" ? (
                    <Field key={f} label={label(conn.kind, f)} className="sm:col-span-2"><Textarea rows={3} className="font-mono text-xs" spellCheck={false}
                      value={typeof conn.config?.[f] === "string" ? String(conn.config?.[f]) : JSON.stringify(conn.config?.[f] ?? {})}
                      onChange={(e) => setConn({ ...conn, config: { ...conn.config, [f]: e.target.value } })} /></Field>
                  ) : f === "folder_by" ? (
                    <Field key={f} label={label(conn.kind, f)}><Select value={String(conn.config?.[f] ?? "none")} onChange={(e) => setConn({ ...conn, config: { ...conn.config, [f]: e.target.value } })}>
                      <option value="none">Non : tout dans le dossier cible</option><option value="sender">Par expéditeur</option>
                      <option value="sender_month">Par expéditeur puis par mois</option><option value="month">Par mois</option></Select></Field>
                  ) : BOOL.has(f) ? (
                    <div key={f} className="flex items-end"><SwitchField checked={!!conn.config?.[f]} onChange={(v) => setConn({ ...conn, config: { ...conn.config, [f]: v } })} label={label(conn.kind, f)} /></div>
                  ) : (
                    <Field key={f} label={label(conn.kind, f)} className={f === "allowed_senders" ? "sm:col-span-2" : undefined}><Input value={Array.isArray(conn.config?.[f]) ? (conn.config?.[f] as string[]).join(", ") : String(conn.config?.[f] ?? "")}
                      onChange={(e) => setConn({ ...conn, config: { ...conn.config, [f]: f === "port" ? Number(e.target.value) : f === "allowed_senders" ? e.target.value.split(",").map((x) => x.trim()).filter(Boolean) : e.target.value } })} /></Field>))}
                </div>
              </FormSection>)}
            {!!k?.secrets.length && (
              <FormSection title="Identifiants" description="Chiffrés sur le serveur, jamais réaffichés." icon={KeyRound}>
                <div className="grid gap-4 sm:grid-cols-2">
                  {k.secrets.map((f) => (
                    <Field key={f} label={label(conn.kind, f)} className={MULTILINE.has(f) ? "sm:col-span-2" : undefined} hint={conn.secrets_set?.[f] ? "Déjà enregistré — laissez vide pour le conserver." : undefined}>
                      {MULTILINE.has(f)
                        ? <Textarea rows={4} className="font-mono text-xs" spellCheck={false} value={conn.secrets?.[f] ?? ""} onChange={(e) => setConn({ ...conn, secrets: { ...conn.secrets, [f]: e.target.value } })} />
                        : <Input icon={KeyRound} type="password" value={conn.secrets?.[f] ?? ""} onChange={(e) => setConn({ ...conn, secrets: { ...conn.secrets, [f]: e.target.value } })} autoComplete="new-password" placeholder={conn.secrets_set?.[f] ? "••••••••" : ""} />}
                    </Field>))}
                </div>
              </FormSection>)}
            <FormSection title="Classement des documents importés" icon={FolderTree}>
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="Dossier de destination" optional><Select value={conn.target_folder_id ?? ""} onChange={(e) => setConn({ ...conn, target_folder_id: e.target.value || null })}><option value="">Racine</option>{folders.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}</Select></Field>
                <Field label="Type de document"><Select value={conn.document_type_id ?? ""} onChange={(e) => setConn({ ...conn, document_type_id: e.target.value || null })}><option value="">Classification automatique</option>{types.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</Select></Field>
                <Field label="Planification">
                  <Select value={String((conn.config?.schedule as { mode?: string } | undefined)?.mode ?? "interval")}
                          onChange={(e) => setConn({ ...conn, config: { ...conn.config, schedule: { ...((conn.config?.schedule as object) ?? {}), mode: e.target.value } } })}>
                    <option value="interval">Toutes les N minutes</option><option value="daily">Une fois par jour</option><option value="manual">Manuelle uniquement</option>
                  </Select>
                </Field>
                {((conn.config?.schedule as { mode?: string } | undefined)?.mode ?? "interval") === "interval" && (
                  <Field label="Fréquence de relève"><Input type="number" min={5} value={conn.poll_minutes ?? 15} suffix="min" onChange={(e) => setConn({ ...conn, poll_minutes: Number(e.target.value) })} /></Field>)}
                {(conn.config?.schedule as { mode?: string } | undefined)?.mode === "daily" && (
                  <Field label="Heure"><Input type="number" min={0} max={23} suffix="h" value={Number((conn.config?.schedule as { hour?: number }).hour ?? 2)}
                    onChange={(e) => setConn({ ...conn, config: { ...conn.config, schedule: { mode: "daily", hour: Number(e.target.value) } } })} /></Field>)}
                <div className="flex items-end"><SwitchField checked={conn.is_active ?? true} onChange={(v) => setConn({ ...conn, is_active: v })} label="Connecteur actif" /></div>
              </div>
            </FormSection>
          </div>)}
      </Dialog>
      <Dialog open={!!secret} onOpenChange={(o) => !o && setSecret(null)} title={secret?.title ?? ""}>
        <div className="flex gap-2"><code className="flex-1 break-all rounded-md bg-muted p-3 text-xs">{secret?.value}</code>
          <Button size="icon" variant="outline" onClick={() => { navigator.clipboard.writeText(secret?.value ?? ""); toast.success("Copié"); }}><Copy /></Button></div>
      </Dialog>
    </div>
  );
}
