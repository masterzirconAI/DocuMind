import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Mail, Save, Send, Server, XCircle } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { useSessionStore } from "@/stores/session";
import { Badge, Button, Card, Field, Input, PageHeader, Select, Switch } from "@/components/ui/primitives";
import { formatDateTime } from "@/utils/format";

type Smtp = { enabled: boolean; host: string | null; port: number; username: string | null; password_hint: string | null;
              security: "starttls" | "ssl" | "none"; from_name: string; from_email: string | null; reply_to: string | null;
              updated_at: string | null; last_test: { ok: boolean; at: string; to: string } | null;
              active_source: "pilot" | "environment" | "none"; environment_configured: boolean };

const ERRORS: Record<string, string> = {
  smtp_incomplete: "Renseignez le serveur et l'adresse d'expédition avant d'activer.",
  invalid_host: "Saisissez un nom de serveur comme smtp.exemple.fr.",
  invalid_from: "L'adresse d'expédition n'est pas valide.",
};
const PORTS: Record<Smtp["security"], number> = { starttls: 587, ssl: 465, none: 25 };

export default function PilotSmtpPage() {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["pilot-smtp"], queryFn: () => api<Smtp>("/platform/smtp") });
  const canAdmin = useSessionStore((s) => s.session?.platform_capabilities.includes("platform:administer") ?? false);
  const me = useSessionStore((s) => s.session?.user.email ?? "");
  const [f, setF] = useState({ enabled: false, host: "", port: 587, username: "", password: "", clear_password: false,
                               security: "starttls" as Smtp["security"], from_name: "Doctasens AI", from_email: "", reply_to: "" });
  const [to, setTo] = useState("");
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; detail: string } | null>(null);
  useEffect(() => {
    if (!data) return;
    setF({ enabled: data.enabled, host: data.host ?? "", port: data.port, username: data.username ?? "", password: "", clear_password: false,
           security: data.security, from_name: data.from_name, from_email: data.from_email ?? "", reply_to: data.reply_to ?? "" });
  }, [data]);
  useEffect(() => { if (!to && me.includes("@") && !me.endsWith(".internal")) setTo(me); }, [me, to]);

  const save = async () => {
    setSaving(true);
    try {
      await api("/platform/smtp", { method: "PUT", body: { ...f, password: f.password || null } });
      toast.success("Paramètres d'envoi enregistrés : ils s'appliquent dès le prochain e-mail");
      await qc.invalidateQueries({ queryKey: ["pilot-smtp"] });
    } catch (e) {
      toast.error(ERRORS[(e as { code?: string }).code ?? ""] ?? (e as Error).message);
    } finally { setSaving(false); }
  };
  const test = async () => {
    setTesting(true); setResult(null);
    try { setResult(await api<{ ok: boolean; detail: string }>("/platform/smtp/test", { method: "POST", body: { to } })); }
    catch (e) { setResult({ ok: false, detail: (e as Error).message }); }
    finally { setTesting(false); void qc.invalidateQueries({ queryKey: ["pilot-smtp"] }); }
  };
  if (!data) return null;
  const source = { pilot: ["green", "Paramètres du portail actifs"], environment: ["blue", "Paramètres du serveur (variables d'environnement)"], none: ["amber", "Aucun envoi d'e-mail configuré"] } as const;

  return (
    <>
      <PageHeader title="Envoi des e-mails (SMTP)"
                  description="Invitations, réinitialisations de mot de passe, notifications et messages de bienvenue des démos partent par ce serveur. Les modifications s'appliquent dès le prochain e-mail, sans redémarrage." />
      <div className="mb-5 flex flex-wrap items-center gap-3 rounded-xl border bg-card p-4 shadow-sm">
        <span className="flex size-10 items-center justify-center rounded-xl bg-primary/10 text-primary"><Server className="size-5" /></span>
        <div className="min-w-0 flex-1">
          <div className="text-sm font-semibold">État de l'envoi</div>
          <div className="text-xs text-muted-foreground">{data.updated_at ? `Modifié le ${formatDateTime(data.updated_at)}` : "Jamais configuré depuis le portail"}
            {data.last_test && ` · dernier test ${data.last_test.ok ? "réussi" : "échoué"} le ${formatDateTime(data.last_test.at)}`}</div>
        </div>
        <Badge tone={source[data.active_source][0]}>{source[data.active_source][1]}</Badge>
      </div>

      <div className="grid gap-5 xl:grid-cols-[1.4fr_1fr]">
        <Card className="space-y-4 p-5">
          <div className="grid gap-4 sm:grid-cols-[1fr_120px]">
            <Field label="Serveur SMTP"><Input value={f.host} disabled={!canAdmin} placeholder="smtp.exemple.fr" onChange={(e) => setF({ ...f, host: e.target.value })} /></Field>
            <Field label="Port"><Input type="number" value={f.port} disabled={!canAdmin} onChange={(e) => setF({ ...f, port: Number(e.target.value) || 587 })} /></Field>
          </div>
          <Field label="Sécurité de la connexion">
            <Select value={f.security} disabled={!canAdmin} onChange={(e) => { const s = e.target.value as Smtp["security"]; setF({ ...f, security: s, port: PORTS[s] }); }}>
              <option value="starttls">STARTTLS (port 587, recommandé)</option>
              <option value="ssl">SSL/TLS direct (port 465)</option>
              <option value="none">Aucune (réseau interne uniquement)</option>
            </Select>
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Identifiant"><Input value={f.username} disabled={!canAdmin} autoComplete="off" onChange={(e) => setF({ ...f, username: e.target.value })} /></Field>
            <Field label="Mot de passe" hint={data.password_hint ? `Enregistré (${data.password_hint}). Laissez vide pour le conserver.` : "Chiffré en base, jamais réaffiché."}>
              <Input type="password" autoComplete="new-password" value={f.password} disabled={!canAdmin} placeholder={data.password_hint ? "••••••••" : ""}
                     onChange={(e) => setF({ ...f, password: e.target.value, clear_password: false })} />
            </Field>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Nom de l'expéditeur"><Input value={f.from_name} disabled={!canAdmin} onChange={(e) => setF({ ...f, from_name: e.target.value })} /></Field>
            <Field label="Adresse d'expédition"><Input type="email" value={f.from_email} disabled={!canAdmin} placeholder="no-reply@votre-domaine.fr" onChange={(e) => setF({ ...f, from_email: e.target.value })} /></Field>
          </div>
          <Field label="Adresse de réponse (facultatif)"><Input type="email" value={f.reply_to} disabled={!canAdmin} placeholder="support@votre-domaine.fr" onChange={(e) => setF({ ...f, reply_to: e.target.value })} /></Field>
          <div className="flex items-center justify-between gap-3 rounded-xl border p-3 text-sm">
            <span><span className="font-medium">Utiliser ces paramètres</span>
              <span className="block text-xs text-muted-foreground">{data.environment_configured ? "Désactivé : le serveur configuré par variables d'environnement reste utilisé." : "Désactivé : aucun e-mail n'est envoyé (les liens restent affichés à l'écran)."}</span></span>
            <Switch checked={f.enabled} disabled={!canAdmin} onChange={(v) => setF({ ...f, enabled: v })} label="Utiliser ces paramètres" />
          </div>
          {canAdmin && (
            <div className="flex flex-wrap justify-between gap-2">
              {data.password_hint ? <Button variant="ghost" onClick={() => setF({ ...f, password: "", clear_password: true })}>Effacer le mot de passe enregistré</Button> : <span />}
              <Button loading={saving} onClick={save}><Save className="size-4" /> Enregistrer</Button>
            </div>
          )}
        </Card>

        <div className="h-fit space-y-5">
        <Card className="space-y-2 p-5 text-[13px] text-muted-foreground">
          <div className="text-sm font-semibold text-foreground">Personnalisation par organisation</div>
          <p>Chaque tenant peut avoir son nom d'expéditeur, son adresse de réponse et son logo (Console Pilote → « Gérer l'organisation » → onglet « E-mails », ou l'administrateur dans « E-mails & logo »). Tous les e-mails portent le QR code Doctasens AI.</p>
        </Card>
        <Card className="h-fit space-y-4 p-5">
          <div className="flex items-center gap-2 text-sm font-semibold"><Mail className="size-4 text-primary" /> Envoyer un e-mail de test</div>
          <p className="text-[13px] text-muted-foreground">Le test utilise les paramètres actifs (enregistrez d'abord vos modifications).</p>
          <Field label="Destinataire"><Input type="email" value={to} onChange={(e) => setTo(e.target.value)} placeholder="vous@exemple.fr" /></Field>
          {result && (
            <div className={`flex items-start gap-2 rounded-lg px-3 py-2 text-sm ${result.ok ? "bg-emerald-50 text-emerald-800" : "bg-red-50 text-red-800"}`} role="status">
              {result.ok ? <CheckCircle2 className="mt-0.5 size-4 shrink-0" /> : <XCircle className="mt-0.5 size-4 shrink-0" />} {result.detail}
            </div>
          )}
          <Button className="w-full" variant="outline" loading={testing} disabled={!canAdmin || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(to)} onClick={test}>
            <Send className="size-4" /> Envoyer le test
          </Button>
        </Card>
        </div>
      </div>
    </>
  );
}
