import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { BadgeCheck, Copy, Download, ExternalLink, ShieldOff } from "lucide-react";
import { api, downloadFile } from "@/api/client";
import { act } from "@/lib/act";
import { formatDateTime } from "@/utils/format";
import { Badge, Button, Field, Textarea } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";
import { t } from "@/i18n";

interface CertOut {
  verification_id: string; version: number; status: string; current: boolean; issued_at: string; revoked_at: string | null;
  revoked_reason: string | null; document_sha256: string; has_certified_pdf: boolean; verification_url: string;
}

/**
 * System certification: the organisation seals a PDF version with its Key Vault key and stamps a QR code that
 * anyone can check on the public verification page. Different from a signature (a person's consent).
 */
export function DocumentCertification({ docId, title, isPdf, canCertify }: { docId: string; title: string; isPdf: boolean; canCertify: boolean }) {
  const qc = useQueryClient();
  const health = useQuery({ queryKey: ["health"], queryFn: () => api<{ capabilities: Record<string, string> }>("/health/ready"), staleTime: 300_000 });
  const q = useQuery({ queryKey: ["certifications", docId], queryFn: () => api<CertOut[]>(`/documents/${docId}/certifications`) });
  const [revoking, setRevoking] = useState<CertOut | null>(null);
  const [reason, setReason] = useState("");
  const configured = health.data?.capabilities?.certification === "azure_key_vault";
  const current = q.data?.find((c) => c.current && c.status === "authentic");

  const certify = () => act(() => api(`/documents/${docId}/certify`, { method: "POST" }),
    { ok: t("Version certifiée"), qc, keys: [["certifications", docId]] });

  return (
    <div className="space-y-3 border-t p-4">
      <div className="flex items-center gap-2">
        <BadgeCheck className="size-4 text-primary" />
        <h3 className="text-sm font-medium">{t("Certification de l'organisation")}</h3>
      </div>
      <p className="text-xs text-muted-foreground">{t("Scelle la version actuelle avec la clé de l'organisation et y ajoute un QR code de vérification publique. À la différence d'une signature, elle n'engage aucune personne.")}</p>
      {canCertify && isPdf && !current && (
        configured
          ? <Button size="sm" variant="outline" className="w-full" onClick={certify}><BadgeCheck /> {t("Certifier la version actuelle")}</Button>
          : <p className="rounded-md bg-muted/60 p-2 text-xs text-muted-foreground">Non configurée : renseignez la clé Azure Key Vault de certification (voir la documentation de déploiement).</p>
      )}
      {(q.data ?? []).map((c) => (
        <div key={c.verification_id} className="space-y-1.5 rounded-lg border p-3 text-sm">
          <div className="flex items-center gap-2">
            <span className="font-medium">v{c.version}</span>
            {c.status === "revoked" ? <Badge tone="red">{t("Révoqué")}</Badge> : c.current ? <Badge tone="green">{t("Valide")}</Badge> : <Badge tone="amber">{t("Version remplacée")}</Badge>}
            <span className="ml-auto text-xs text-muted-foreground">{formatDateTime(c.issued_at)}</span>
          </div>
          <p className="break-all font-mono text-[11px] text-muted-foreground">SHA-256 {c.document_sha256.slice(0, 32)}…</p>
          {c.revoked_reason && <p className="text-xs text-muted-foreground">Motif : {c.revoked_reason}</p>}
          <div className="flex flex-wrap gap-1">
            <Button size="sm" variant="ghost" onClick={() => window.open(new URL(c.verification_url).pathname, "_blank", "noopener")}><ExternalLink /> {t("Vérifier")}</Button>
            <Button size="sm" variant="ghost" onClick={() => navigator.clipboard.writeText(c.verification_url).then(() => toast.success("Lien de vérification copié"))}><Copy /> {t("Lien")}</Button>
            {c.current && c.status === "authentic" && c.has_certified_pdf && (
              <Button size="sm" variant="ghost" onClick={() => downloadFile(`/documents/${docId}/certified`, `${title} - certifié.pdf`)}><Download /> {t("PDF certifié")}</Button>
            )}
            {canCertify && c.status !== "revoked" && <Button size="sm" variant="ghost" onClick={() => { setReason(""); setRevoking(c); }}><ShieldOff /> {t("Révoquer")}</Button>}
          </div>
        </div>
      ))}
      {revoking && (
        <Dialog open onOpenChange={(o) => !o && setRevoking(null)} title={`Révoquer le certificat v${revoking.version} ?`}
                description={t("La page de vérification publique affichera « révoqué ». Cette action est définitive et tracée.")}
                footer={<><Button variant="outline" onClick={() => setRevoking(null)}>{t("Annuler")}</Button>
                  <Button variant="destructive" disabled={reason.trim().length < 3}
                          onClick={() => act(() => api(`/documents/${docId}/certifications/${revoking.verification_id}/revoke`, { method: "POST", body: { reason } }),
                            { ok: t("Certificat révoqué"), qc, keys: [["certifications", docId]] }).then(() => setRevoking(null))}>{t("Révoquer")}</Button></>}>
          <Field label={t("Motif")}><Textarea rows={3} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
        </Dialog>
      )}
    </div>
  );
}
