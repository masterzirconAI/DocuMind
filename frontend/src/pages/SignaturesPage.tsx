import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FileSignature } from "lucide-react";
import { api } from "@/api/client";
import { EmptyState, PageHeader, Select, Skeleton } from "@/components/ui/primitives";
import { SignatureRequestCard, type SignatureRequestOut } from "@/features/signatures/Signatures";
import { cn } from "@/utils/format";
import { t } from "@/i18n";

const SCOPES = [
  { id: "to_sign", label: t("À signer") },
  { id: "sent", label: t("Envoyées") },
] as const;

/** Signature inbox: requests where I sign, and requests I sent. */
export default function SignaturesPage() {
  const qc = useQueryClient();
  const [scope, setScope] = useState<(typeof SCOPES)[number]["id"]>("to_sign");
  const [status, setStatus] = useState("");
  const q = useQuery({ queryKey: ["signatures", scope, status], queryFn: () => api<SignatureRequestOut[]>("/signatures", { query: { scope, status: status || undefined } }) });
  const awaitingMe = (r: SignatureRequestOut) => r.signers.some((s) => s.is_me && s.awaiting);
  const rows = [...(q.data ?? [])].sort((a, b) => Number(awaitingMe(b)) - Number(awaitingMe(a)));
  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <PageHeader title={t("Signatures")} description={t("Documents à signer et demandes de signature que vous avez envoyées.")} />
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex rounded-lg border bg-card p-0.5" role="tablist">
          {SCOPES.map((s) => (
            <button key={s.id} role="tab" aria-selected={scope === s.id} onClick={() => setScope(s.id)}
                    className={cn("rounded-md px-3 py-1.5 text-sm", scope === s.id ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground")}>{s.label}</button>
          ))}
        </div>
        <Select aria-label={t("Statut")} className="w-44" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">{t("Tous les statuts")}</option><option value="pending">{t("En cours")}</option><option value="completed">{t("Signés")}</option>
          <option value="declined">{t("Refusés")}</option><option value="cancelled">{t("Annulés")}</option><option value="expired">{t("Expirés")}</option>
        </Select>
      </div>
      {q.isLoading ? <Skeleton className="h-40" /> : rows.length === 0 ? (
        <EmptyState icon={FileSignature} title={scope === "to_sign" ? "Rien à signer" : t("Aucune demande envoyée")}
                    description={scope === "to_sign" ? "Les documents que l'on vous demande de signer apparaîtront ici." : t("Ouvrez un PDF puis « Demander une signature » depuis l'onglet Signatures ou le menu d'actions.")} />
      ) : (
        <div className="space-y-3">
          {rows.map((r) => (
            <div key={r.id} className="space-y-1">
              <Link to={`/documents/${r.document_id}?tab=signatures`} className="text-xs text-primary hover:underline">{r.document_title}</Link>
              <SignatureRequestCard req={r} onChanged={() => qc.invalidateQueries({ queryKey: ["signatures"] })} />
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
