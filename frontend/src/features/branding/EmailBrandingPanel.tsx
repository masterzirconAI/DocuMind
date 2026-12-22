import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ImagePlus, Mail, QrCode, Save, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { Button, Card, Field, Input } from "@/components/ui/primitives";

type Branding = { tenant_name: string | null; sender_name: string | null; reply_to: string | null; display_name: string;
                  has_logo: boolean; logo_data_url: string | null; about_url: string };
const ERRORS: Record<string, string> = {
  invalid_sender_name: "Nom d'expéditeur : 80 caractères au plus, sans < > ni guillemets.", invalid_reply_to: "Adresse de réponse invalide.",
  logo_format: "Utilisez une image PNG, JPEG ou WebP.", logo_too_large: "Le logo doit faire 1 Mo au plus.",
};
const errMsg = (e: unknown) => ERRORS[(e as { code?: string }).code ?? ""] ?? (e as Error).message;

/** How the organisation's e-mails look: display name, reply-to, company logo, with a live preview. */
export function EmailBrandingPanel({ mode, tenantId, canManage }: { mode: "tenant" | "pilot"; tenantId?: string; canManage: boolean }) {
  const qc = useQueryClient();
  const base = mode === "pilot" ? `/platform/tenants/${tenantId}/branding` : "/tenant/branding";
  const key = ["branding", mode, tenantId ?? "me"];
  const { data } = useQuery({ queryKey: key, queryFn: () => api<Branding>(base) });
  const [form, setForm] = useState({ sender_name: "", reply_to: "" });
  const [preview, setPreview] = useState("");
  const [busy, setBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const loadPreview = async () => {
    try { setPreview(await (await api<Response>(`${base}/preview`, { raw: true })).text()); } catch { setPreview(""); }
  };
  useEffect(() => { if (data) { setForm({ sender_name: data.sender_name ?? "", reply_to: data.reply_to ?? "" }); void loadPreview(); } }, [data]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    try { await fn(); toast.success(ok); await qc.invalidateQueries({ queryKey: key }); } catch (e) { toast.error(errMsg(e)); } finally { setBusy(false); }
  };
  const upload = (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    void run(() => api(`${base}/logo`, { method: "POST", body: fd }), "Logo enregistré : il signe désormais vos e-mails");
  };
  if (!data) return null;

  return (
    <div className="grid gap-5 xl:grid-cols-[1fr_1.1fr]" data-testid="email-branding">
      <div className="space-y-5">
        <Card className="space-y-4 p-5">
          <div className="flex items-center gap-2 text-sm font-semibold"><Mail className="size-4 text-primary" /> Expéditeur</div>
          <Field label="Nom affiché (facultatif)" hint={`Vide : le nom de l'organisation est utilisé (« ${data.tenant_name ?? ""} »). L'adresse d'envoi reste celle de la plateforme.`}>
            <Input value={form.sender_name} disabled={!canManage} placeholder={data.tenant_name ?? ""} onChange={(e) => setForm({ ...form, sender_name: e.target.value })} />
          </Field>
          <Field label="Adresse de réponse (facultatif)" hint="Les réponses des destinataires arrivent ici.">
            <Input type="email" value={form.reply_to} disabled={!canManage} placeholder="contact@entreprise.fr" onChange={(e) => setForm({ ...form, reply_to: e.target.value })} />
          </Field>
          {canManage && <div className="flex justify-end"><Button loading={busy} onClick={() => run(() => api(base, { method: "PUT", body: form }), "Expéditeur enregistré")}><Save className="size-4" /> Enregistrer</Button></div>}
        </Card>

        <Card className="space-y-4 p-5">
          <div className="flex items-center gap-2 text-sm font-semibold"><ImagePlus className="size-4 text-primary" /> Logo de l'entreprise</div>
          <div className="flex items-center gap-4">
            <div className="flex h-20 w-48 items-center justify-center rounded-xl border border-dashed bg-muted/30 p-2">
              {data.logo_data_url ? <img src={data.logo_data_url} alt="Logo" className="max-h-full max-w-full object-contain" /> : <span className="text-xs text-muted-foreground">Aucun logo</span>}
            </div>
            <div className="text-xs text-muted-foreground">PNG, JPEG ou WebP, 1 Mo au plus. Redimensionné automatiquement (480 × 160 max) et placé en en-tête et en signature de chaque e-mail.</div>
          </div>
          {canManage && (
            <div className="flex flex-wrap gap-2">
              <input ref={fileRef} type="file" accept="image/png,image/jpeg,image/webp" className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); e.target.value = ""; }} />
              <Button variant="outline" loading={busy} onClick={() => fileRef.current?.click()}><ImagePlus className="size-4" /> {data.has_logo ? "Remplacer" : "Importer un logo"}</Button>
              {data.has_logo && <Button variant="ghost" onClick={() => run(() => api(`${base}/logo`, { method: "DELETE" }), "Logo retiré")}><Trash2 className="size-4 text-destructive" /> Retirer</Button>}
            </div>
          )}
        </Card>

        <Card className="flex items-start gap-3 p-5 text-[13px] text-muted-foreground">
          <QrCode className="mt-0.5 size-5 shrink-0 text-primary" />
          <p>Chaque e-mail porte en pied de page un QR code Doctasens AI. Scanné, il ouvre <a href={data.about_url} target="_blank" rel="noopener noreferrer" className="font-medium text-primary hover:underline">{data.about_url}</a>.</p>
        </Card>
      </div>

      <Card className="overflow-hidden">
        <div className="flex items-center justify-between border-b px-5 py-3 text-sm">
          <span className="font-semibold">Aperçu d'un e-mail</span>
          <span className="text-xs text-muted-foreground">De : {data.display_name}</span>
        </div>
        <iframe title="Aperçu de l'e-mail" sandbox="" srcDoc={preview} className="h-[620px] w-full bg-[#f4f5fb]" />
      </Card>
    </div>
  );
}
