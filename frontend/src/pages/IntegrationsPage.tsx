import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, KeyRound, Mail, Play, Plus, Trash2, Webhook } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { act } from "@/lib/act";
import { useDocumentTypes, useFolders } from "@/hooks/queries";
import { useCan } from "@/stores/session";
import { formatDateTime, timeAgo } from "@/utils/format";
import { Badge, Button, Card, CardHeader, Field, Input, PageHeader, Select, SwitchField } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";

type Key = { id: string; name: string; prefix: string; scopes: string[]; status: string; expires_at: string | null; last_used_at: string | null; key?: string | null };
type Hook = { id: string; url: string; description: string | null; events: string[]; is_active: boolean; last_status: string | null; last_delivery_at: string | null; secret?: string };
type Conn = { id: string; name: string; kind: string; kind_label: string; config: Record<string, unknown>; secrets_set: Record<string, boolean>; target_folder_id: string | null;
              document_type_id: string | null; tags: string[]; poll_minutes: number; is_active: boolean; last_run_at: string | null; last_status: string | null; last_error: string | null; last_imported: number };
type Kinds = Record<string, { label: string; config: string[]; secrets: string[] }>;
const LABELS: Record<string, string> = {
  host: "Serveur", port: "Port", username: "Identifiant", mailbox: "Dossier IMAP", use_ssl: "SSL", allowed_senders: "Expéditeurs / domaines autorisés (séparés par des virgules)",
  mark_seen: "Marquer comme lu", require_review: "Pré-classer et attendre la validation", password: "Mot de passe", azure_tenant_id: "Tenant Azure", client_id: "Client ID",
  drive_id: "Drive ID", folder_path: "Dossier", client_secret: "Secret client", path: "Chemin (sous la racine autorisée)",
};
const BOOL = new Set(["use_ssl", "mark_seen", "require_review"]);

export default function IntegrationsPage() {
  const can = useCan();
  const qc = useQueryClient();
  const { data: keys = [] } = useQuery({ queryKey: ["api-keys"], queryFn: () => api<Key[]>("/integrations/api-keys") });
  const { data: hooks = [] } = useQuery({ queryKey: ["webhooks"], queryFn: () => api<Hook[]>("/integrations/webhooks") });
  const { data: events = {} } = useQuery({ queryKey: ["webhook-events"], queryFn: () => api<Record<string, string>>("/integrations/webhooks/events") });
  const { data: conns = [] } = useQuery({ queryKey: ["connectors"], queryFn: () => api<Conn[]>("/integrations/connectors") });
  const { data: kinds = {} } = useQuery({ queryKey: ["connector-kinds"], queryFn: () => api<Kinds>("/integrations/connectors/kinds") });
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

  return (
    <div className="space-y-5">
      <PageHeader title="Intégrations" description="Connecteurs d'import (boîte e-mail, SharePoint, dossier surveillé), API et webhooks." />
      <Card>
        <CardHeader title="Connecteurs d'import" description="La boîte e-mail par défaut : les mails d'expéditeurs autorisés sont importés, lus en OCR, pré-classés et attendent la validation."
                    actions={admin && <Button size="sm" onClick={() => setConn({ kind: "imap", name: "Boîte de réception", config: { port: 993, use_ssl: true, mailbox: "INBOX", mark_seen: true, require_review: true }, poll_minutes: 15, is_active: true, tags: [] })}><Plus /> Ajouter</Button>} />
        <div className="divide-y">{conns.map((c) => (
          <div key={c.id} className="flex flex-wrap items-center gap-3 px-5 py-3 text-sm">
            <Mail className="size-4 text-muted-foreground" />
            <div className="min-w-0 flex-1"><div className="font-medium">{c.name} <span className="font-normal text-muted-foreground">· {c.kind_label}</span></div>
              <div className="text-xs text-muted-foreground">{c.last_run_at ? `Dernier passage ${timeAgo(c.last_run_at)} · ${c.last_imported} importé(s)` : "Jamais exécuté"}{c.last_error ? ` · ${c.last_error}` : ""}</div></div>
            <Badge tone={c.last_status === "error" ? "red" : c.is_active ? "green" : "neutral"}>{c.last_status === "error" ? "Erreur" : c.is_active ? "Actif" : "Inactif"}</Badge>
            {admin && <>
              <Button size="sm" variant="ghost" onClick={() => act(() => api(`/integrations/connectors/${c.id}/run`, { method: "POST" }), { ok: "Exécution terminée", qc, keys: [["connectors"]] })}><Play /> Lancer</Button>
              <Button size="sm" variant="outline" onClick={() => setConn({ ...c, secrets: {} })}>Modifier</Button>
              <Button size="icon" variant="ghost" onClick={() => window.confirm("Supprimer ce connecteur ?") && act(() => api(`/integrations/connectors/${c.id}`, { method: "DELETE" }), { qc, keys: [["connectors"]] })}><Trash2 /></Button></>}
          </div>))}
          {!conns.length && <p className="px-5 py-4 text-sm text-muted-foreground">Aucun connecteur.</p>}</div>
      </Card>
      <Card>
        <CardHeader title="Clés API" description="Accès programmatique (en-tête Authorization: Bearer dmk_… ou X-API-Key)." actions={admin && <Button size="sm" onClick={() => setKeyForm({ name: "", scopes: "document:read" })}><KeyRound /> Nouvelle clé</Button>} />
        <div className="divide-y">{keys.map((x) => (
          <div key={x.id} className="flex flex-wrap items-center gap-3 px-5 py-3 text-sm">
            <div className="min-w-0 flex-1"><div className="font-medium">{x.name} <code className="text-xs text-muted-foreground">{x.prefix}…</code></div>
              <div className="text-xs text-muted-foreground">{x.scopes.join(", ")} · {x.last_used_at ? `utilisée ${timeAgo(x.last_used_at)}` : "jamais utilisée"}{x.expires_at ? ` · expire le ${formatDateTime(x.expires_at)}` : ""}</div></div>
            <Badge tone={x.status === "active" ? "green" : "neutral"}>{x.status}</Badge>
            {admin && x.status === "active" && <Button size="sm" variant="outline" onClick={() => act(() => api(`/integrations/api-keys/${x.id}/revoke`, { method: "POST" }), { ok: "Clé révoquée", qc, keys: [["api-keys"]] })}>Révoquer</Button>}
          </div>))}{!keys.length && <p className="px-5 py-4 text-sm text-muted-foreground">Aucune clé.</p>}</div>
      </Card>
      <Card>
        <CardHeader title="Webhooks" description="Notifications HTTP signées (HMAC) vers vos systèmes." actions={admin && <Button size="sm" onClick={() => setHookForm({ url: "https://", description: "", events: ["document.published"] })}><Webhook /> Nouveau webhook</Button>} />
        <div className="divide-y">{hooks.map((h) => (
          <div key={h.id} className="flex flex-wrap items-center gap-3 px-5 py-3 text-sm">
            <div className="min-w-0 flex-1"><div className="truncate font-medium">{h.url}</div><div className="text-xs text-muted-foreground">{h.events.join(", ")}{h.last_delivery_at ? ` · dernier envoi ${timeAgo(h.last_delivery_at)}` : ""}</div></div>
            <Badge tone={h.last_status === "failed" ? "red" : "green"}>{h.last_status ?? "—"}</Badge>
            {admin && <>
              <Button size="sm" variant="ghost" onClick={() => act(() => api(`/integrations/webhooks/${h.id}/test`, { method: "POST" }), { ok: "Événement de test envoyé", qc, keys: [["webhooks"]] })}>Tester</Button>
              <Button size="icon" variant="ghost" onClick={() => window.confirm("Supprimer ce webhook ?") && act(() => api(`/integrations/webhooks/${h.id}`, { method: "DELETE" }), { qc, keys: [["webhooks"]] })}><Trash2 /></Button></>}
          </div>))}{!hooks.length && <p className="px-5 py-4 text-sm text-muted-foreground">Aucun webhook.</p>}</div>
      </Card>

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
      <Dialog open={!!conn} onOpenChange={(o) => !o && setConn(null)} title={conn?.id ? "Modifier le connecteur" : "Nouveau connecteur"} size="lg"
              footer={<><Button variant="outline" onClick={() => setConn(null)}>Annuler</Button><Button onClick={saveConn} disabled={!conn?.name}>Enregistrer</Button></>}>
        {conn && (
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Nom"><Input value={conn.name ?? ""} onChange={(e) => setConn({ ...conn, name: e.target.value })} /></Field>
            <Field label="Type"><Select value={conn.kind} disabled={!!conn.id} onChange={(e) => setConn({ ...conn, kind: e.target.value, config: {} })}>{Object.entries(kinds).map(([k2, v]) => <option key={k2} value={k2}>{v.label}</option>)}</Select></Field>
            {k?.config.map((f) => BOOL.has(f) ? (
              <div key={f} className="flex items-end"><SwitchField checked={!!conn.config?.[f]} onChange={(v) => setConn({ ...conn, config: { ...conn.config, [f]: v } })} label={LABELS[f] ?? f} /></div>
            ) : (
              <Field key={f} label={LABELS[f] ?? f}><Input value={Array.isArray(conn.config?.[f]) ? (conn.config?.[f] as string[]).join(", ") : String(conn.config?.[f] ?? "")}
                onChange={(e) => setConn({ ...conn, config: { ...conn.config, [f]: f === "port" ? Number(e.target.value) : f === "allowed_senders" ? e.target.value.split(",").map((s) => s.trim()).filter(Boolean) : e.target.value } })} /></Field>))}
            {k?.secrets.map((f) => (
              <Field key={f} label={LABELS[f] ?? f} hint={conn.secrets_set?.[f] ? "Déjà enregistré — laissez vide pour le conserver." : "Chiffré, jamais réaffiché."}>
                <Input type="password" value={conn.secrets?.[f] ?? ""} onChange={(e) => setConn({ ...conn, secrets: { ...conn.secrets, [f]: e.target.value } })} autoComplete="new-password" /></Field>))}
            <Field label="Dossier de destination"><Select value={conn.target_folder_id ?? ""} onChange={(e) => setConn({ ...conn, target_folder_id: e.target.value || null })}><option value="">—</option>{folders.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}</Select></Field>
            <Field label="Type de document par défaut"><Select value={conn.document_type_id ?? ""} onChange={(e) => setConn({ ...conn, document_type_id: e.target.value || null })}><option value="">Classification automatique</option>{types.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</Select></Field>
            <Field label="Fréquence (minutes)"><Input type="number" min={5} value={conn.poll_minutes ?? 15} onChange={(e) => setConn({ ...conn, poll_minutes: Number(e.target.value) })} /></Field>
            <div className="flex items-end"><SwitchField checked={conn.is_active ?? true} onChange={(v) => setConn({ ...conn, is_active: v })} label="Actif" /></div>
          </div>)}
      </Dialog>
      <Dialog open={!!secret} onOpenChange={(o) => !o && setSecret(null)} title={secret?.title ?? ""}>
        <div className="flex gap-2"><code className="flex-1 break-all rounded-md bg-muted p-3 text-xs">{secret?.value}</code>
          <Button size="icon" variant="outline" onClick={() => { navigator.clipboard.writeText(secret?.value ?? ""); toast.success("Copié"); }}><Copy /></Button></div>
      </Dialog>
    </div>
  );
}
