import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Copy, ExternalLink, PlugZap, Save, XCircle } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { useSessionStore } from "@/stores/session";
import { Badge, Button, Card, Field, Input, PageHeader, Switch } from "@/components/ui/primitives";
import { GoogleLogo, MicrosoftLogo } from "@/features/auth/ProviderLogos";
import { formatDateTime } from "@/utils/format";

export type Cfg = { provider: "google" | "microsoft"; label: string; enabled: boolean; configured: boolean; client_id: string | null;
             client_secret_hint: string | null; directory: string | null; auto_provision: boolean; redirect_uri: string;
             last_test_status: string | null; last_test_at: string | null; updated_at: string | null; enforce?: boolean };

const HELP = {
  google: { console: "https://console.cloud.google.com/apis/credentials", steps: "Google Cloud Console → API et services → Identifiants → Créer un ID client OAuth (application Web). Collez l'URI de redirection ci-dessous dans « URI de redirection autorisés »." },
  microsoft: { console: "https://entra.microsoft.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade", steps: "Microsoft Entra → Inscriptions d'applications → Nouvelle inscription (plateforme Web). Collez l'URI de redirection ci-dessous, puis créez un secret client dans « Certificats et secrets »." },
} as const;

export default function PilotSsoPage() {
  const { data = [] } = useQuery({ queryKey: ["pilot-sso"], queryFn: () => api<Cfg[]>("/platform/sso") });
  const canAdmin = useSessionStore((s) => s.session?.platform_capabilities.includes("platform:administer") ?? false);
  return (
    <>
      <PageHeader title="Connexion Google & Microsoft"
                  description="Permettez aux utilisateurs de se connecter avec leur compte Google ou Microsoft. Les secrets sont chiffrés et ne sont jamais réaffichés." />
      <div className="grid gap-5 xl:grid-cols-2">
        {data.map((c) => <ProviderCard key={c.provider} cfg={c} canAdmin={canAdmin} />)}
      </div>
      <Card className="mt-5 p-5 text-sm text-muted-foreground">
        <div className="mb-1.5 font-medium text-foreground">Qui peut se connecter ?</div>
        <ul className="list-disc space-y-1 pl-5">
          <li>Une personne dont le compte existe déjà avec la même adresse e-mail, confirmée par le fournisseur. Le lien est mémorisé.</li>
          <li>Avec la création automatique : une personne dont l'adresse appartient à un domaine vérifié par une organisation (onglet « Domaines » du tenant). Elle rejoint cette organisation comme utilisateur standard.</li>
          <li>Microsoft : l'adresse n'est acceptée que depuis un annuaire précis, ou si Entra certifie le domaine. Cette règle évite qu'un annuaire tiers se fasse passer pour vos utilisateurs.</li>
        </ul>
      </Card>
    </>
  );
}

export function ProviderCard({ cfg, canAdmin, base = "/platform/sso", queryKey = ["pilot-sso"], organisation = false }: {
  cfg: Cfg; canAdmin: boolean; base?: string; queryKey?: unknown[]; organisation?: boolean;
}) {
  const qc = useQueryClient();
  const [form, setForm] = useState({ client_id: "", client_secret: "", directory: "", enabled: false, auto_provision: false, enforce: false });
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [test, setTest] = useState<{ ok: boolean; detail: string } | null>(null);
  useEffect(() => {
    setForm({ client_id: cfg.client_id ?? "", client_secret: "", directory: cfg.directory ?? "organizations", enabled: cfg.enabled, auto_provision: cfg.auto_provision, enforce: !!cfg.enforce });
  }, [cfg]);
  const Logo = cfg.provider === "google" ? GoogleLogo : MicrosoftLogo;
  const help = HELP[cfg.provider];

  const save = async () => {
    setSaving(true);
    try {
      await api(`${base}/${cfg.provider}`, { method: "PUT", body: { ...form, client_secret: form.client_secret || null, ...(organisation ? {} : { enforce: undefined }) } });
      toast.success(`Connexion ${cfg.label} enregistrée`);
      await qc.invalidateQueries({ queryKey });
    } catch (e) {
      const code = (e as { code?: string }).code;
      toast.error(code === "sso_incomplete" ? "Renseignez l'ID client et le secret avant d'activer." : code === "sso_enforce_disabled" ? "Activez la connexion avant de la rendre obligatoire." : (e as Error).message);
    } finally { setSaving(false); }
  };
  const runTest = async () => {
    setTesting(true);
    try { setTest(await api<{ ok: boolean; detail: string }>(`${base}/${cfg.provider}/test`, { method: "POST" })); }
    catch (e) { setTest({ ok: false, detail: (e as Error).message }); }
    finally { setTesting(false); void qc.invalidateQueries({ queryKey }); }
  };

  return (
    <Card className="overflow-hidden" data-testid={`sso-${cfg.provider}`}>
      <div className="flex items-center gap-3 border-b bg-muted/30 px-5 py-4">
        <span className="flex size-10 items-center justify-center rounded-xl border bg-white shadow-sm"><Logo className="size-5" /></span>
        <div className="min-w-0 flex-1">
          <div className="font-semibold">Connexion {cfg.label}</div>
          <div className="text-xs text-muted-foreground">{cfg.updated_at ? `Modifiée le ${formatDateTime(cfg.updated_at)}` : "Jamais configurée"}</div>
        </div>
        {cfg.enforce && <Badge tone="blue">Obligatoire</Badge>}
        {cfg.enabled ? <Badge tone="green">Active</Badge> : cfg.configured ? <Badge tone="amber">Désactivée</Badge> : <Badge tone="neutral">Non configurée</Badge>}
      </div>
      <div className="space-y-4 p-5">
        <p className="text-[13px] text-muted-foreground">
          {help.steps}{" "}
          <a href={help.console} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 font-medium text-primary hover:underline">
            Ouvrir la console <ExternalLink className="size-3" />
          </a>
        </p>
        <Field label="URI de redirection (à déclarer chez le fournisseur)">
          <div className="flex gap-1.5">
            <Input readOnly value={cfg.redirect_uri} className="font-mono text-xs" />
            <Button variant="outline" aria-label="Copier l'URI" onClick={() => { void navigator.clipboard?.writeText(cfg.redirect_uri); toast.success("URI copiée"); }}><Copy className="size-4" /></Button>
          </div>
        </Field>
        <Field label="ID client (Client ID)">
          <Input value={form.client_id} disabled={!canAdmin} onChange={(e) => setForm({ ...form, client_id: e.target.value })}
                 placeholder={cfg.provider === "google" ? "1234-abcd.apps.googleusercontent.com" : "00000000-0000-0000-0000-000000000000"} />
        </Field>
        <Field label="Secret client" hint={cfg.client_secret_hint ? `Secret enregistré (${cfg.client_secret_hint}). Laissez vide pour le conserver.` : "Saisi ici uniquement, jamais dans un chat ni un fichier."}>
          <Input type="password" autoComplete="new-password" value={form.client_secret} disabled={!canAdmin}
                 onChange={(e) => setForm({ ...form, client_secret: e.target.value })} placeholder={cfg.client_secret_hint ? "••••••••" : ""} />
        </Field>
        {cfg.provider === "microsoft" && (
          <Field label="Annuaire (tenant Entra)" hint="« organizations » : tout compte professionnel. Pour n'accepter qu'une entreprise, indiquez son ID d'annuaire ou son domaine (ex. contoso.onmicrosoft.com).">
            <Input value={form.directory} disabled={!canAdmin} onChange={(e) => setForm({ ...form, directory: e.target.value })} />
          </Field>
        )}
        <div className="space-y-3 rounded-xl border p-3">
          <div className="flex items-center justify-between gap-3 text-sm">
            <span><span className="font-medium">Activer la connexion {cfg.label}</span><span className="block text-xs text-muted-foreground">Affiche le bouton actif sur la page de connexion.</span></span>
            <Switch checked={form.enabled} disabled={!canAdmin} onChange={(v) => setForm({ ...form, enabled: v })} label={`Activer ${cfg.label}`} />
          </div>
          <div className="flex items-center justify-between gap-3 text-sm">
            <span><span className="font-medium">Créer automatiquement les comptes</span><span className="block text-xs text-muted-foreground">{organisation ? "Pour les adresses des domaines vérifiés de cette organisation." : "Seulement pour les adresses d'un domaine vérifié par une organisation."}</span></span>
            <Switch checked={form.auto_provision} disabled={!canAdmin} onChange={(v) => setForm({ ...form, auto_provision: v })} label="Création automatique" />
          </div>
          {organisation && (
            <div className="flex items-center justify-between gap-3 text-sm">
              <span><span className="font-medium">Rendre obligatoire</span><span className="block text-xs text-muted-foreground">Les personnes des domaines vérifiés ne peuvent plus se connecter par mot de passe. Les administrateurs de l'organisation et l'équipe plateforme gardent l'accès par mot de passe.</span></span>
              <Switch checked={form.enforce} disabled={!canAdmin} onChange={(v) => setForm({ ...form, enforce: v })} label="Rendre obligatoire" />
            </div>
          )}
        </div>
        {test && (
          <div className={`flex items-center gap-2 rounded-lg px-3 py-2 text-sm ${test.ok ? "bg-emerald-50 text-emerald-800" : "bg-red-50 text-red-800"}`}>
            {test.ok ? <CheckCircle2 className="size-4" /> : <XCircle className="size-4" />} {test.detail}
          </div>
        )}
        {canAdmin && (
          <div className="flex flex-wrap justify-end gap-2">
            <Button variant="outline" loading={testing} onClick={runTest}><PlugZap className="size-4" /> Tester</Button>
            <Button loading={saving} onClick={save}><Save className="size-4" /> Enregistrer</Button>
          </div>
        )}
      </div>
    </Card>
  );
}
