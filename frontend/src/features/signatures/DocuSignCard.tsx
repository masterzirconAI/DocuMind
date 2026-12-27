/** DocuSign connector settings (administrator): JWT grant, encrypted private key, connection test, then activation. */
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, ExternalLink, FileSignature } from "lucide-react";
import { toast } from "sonner";
import { api, ApiError } from "@/api/client";
import { Button, Card, CardHeader, Field, Input, Select, SwitchField, Textarea } from "@/components/ui/primitives";

interface Cfg { enabled: boolean; environment: "demo" | "production"; integration_key: string; user_id: string; account_id: string; base_uri: string | null;
                private_key_set: boolean; tested_at: string | null; account_name: string | null }

export function DocuSignCard() {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["esign-docusign"], queryFn: () => api<Cfg>("/esign/docusign") });
  const [f, setF] = useState<Partial<Cfg> & { private_key?: string }>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [consent, setConsent] = useState<string | null>(null);
  useEffect(() => { if (data) setF({ environment: data.environment, integration_key: data.integration_key, user_id: data.user_id, account_id: data.account_id }); }, [data]);
  const put = async (body: Record<string, unknown>, ok: string) => {
    setBusy("save");
    try { qc.setQueryData(["esign-docusign"], await api<Cfg>("/esign/docusign", { method: "PUT", body })); qc.invalidateQueries({ queryKey: ["esign-providers"] }); toast.success(ok); setF((x) => ({ ...x, private_key: "" })); }
    catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  const test = async () => {
    setBusy("test"); setConsent(null);
    try { qc.setQueryData(["esign-docusign"], await api<Cfg>("/esign/docusign/test", { method: "POST" })); toast.success("Connexion DocuSign réussie"); }
    catch (e) {
      const d = (e as ApiError).details as { consent_url?: string } | undefined;
      if (d?.consent_url) setConsent(d.consent_url);
      toast.error((e as Error).message);
    } finally { setBusy(null); }
  };
  if (!data) return null;
  return (
    <Card>
      <CardHeader icon={FileSignature} title="Signature électronique · DocuSign"
                  description="Envoyez les demandes de signature par le compte DocuSign de l'organisation ; le PDF signé revient comme nouvelle version du document." />
      <div className="grid gap-4 p-5 pt-0 md:grid-cols-2">
        <Field label="Environnement"><Select value={f.environment ?? "demo"} onChange={(e) => setF({ ...f, environment: e.target.value as Cfg["environment"] })}>
          <option value="demo">Démo (developers.docusign.com)</option><option value="production">Production</option></Select></Field>
        <Field label="Clé d'intégration (Integration Key)"><Input value={f.integration_key ?? ""} onChange={(e) => setF({ ...f, integration_key: e.target.value })} /></Field>
        <Field label="Identifiant utilisateur (User ID, GUID)"><Input value={f.user_id ?? ""} onChange={(e) => setF({ ...f, user_id: e.target.value })} /></Field>
        <Field label="Identifiant de compte (facultatif)" hint="Sinon le compte par défaut de l'utilisateur"><Input value={f.account_id ?? ""} onChange={(e) => setF({ ...f, account_id: e.target.value })} /></Field>
        <Field label="Clé privée RSA" className="md:col-span-2" hint={data.private_key_set ? "Une clé est enregistrée (chiffrée, jamais réaffichée). Collez-en une autre pour la remplacer." : "Au format PEM ; elle est chiffrée."}>
          <Textarea rows={3} value={f.private_key ?? ""} onChange={(e) => setF({ ...f, private_key: e.target.value })} placeholder="-----BEGIN RSA PRIVATE KEY-----" /></Field>
      </div>
      <div className="flex flex-wrap items-center gap-3 border-t px-5 py-4">
        <Button variant="outline" loading={busy === "save"} onClick={() => put({ ...f, enabled: data.enabled, private_key: f.private_key || null }, "Réglages DocuSign enregistrés")}>Enregistrer</Button>
        <Button variant="outline" loading={busy === "test"} disabled={!data.private_key_set} onClick={test}>Tester la connexion</Button>
        {data.tested_at && <span className="flex items-center gap-1.5 text-xs text-emerald-700"><CheckCircle2 className="size-4" /> Compte {data.account_name ?? data.account_id} vérifié</span>}
        <span className="ml-auto" />
        <SwitchField checked={data.enabled} disabled={!data.tested_at} onChange={(v) => put({ enabled: v }, v ? "DocuSign activé" : "DocuSign désactivé")} label="Proposer DocuSign aux utilisateurs" />
      </div>
      {consent && (
        <p className="border-t px-5 py-3 text-sm">Autorisez une fois l'application dans DocuSign, puis relancez le test :{" "}
          <a className="inline-flex items-center gap-1 text-primary hover:underline" href={consent} target="_blank" rel="noreferrer">donner le consentement <ExternalLink className="size-3.5" /></a></p>
      )}
    </Card>
  );
}
