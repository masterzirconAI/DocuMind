import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "@/api/client";
import { t } from "@/i18n";

type Verification = {
  status: string;
  authentic: boolean;
  issued_at?: string;
  metadata?: { title?: string; document_type?: string | null; version?: number };
};

const labels: Record<string, string> = {
  authentic: "Document authentique",
  invalid_signature: "Signature cryptographique invalide",
  document_modified: "Le document source a été modifié",
  metadata_modified: "Les métadonnées ont été modifiées",
  certified_pdf_modified: "Le PDF certifié a été modifié",
  revoked: "Certification révoquée",
  obsolete_version: "Cette certification concerne une ancienne version",
  not_found: "Certification introuvable",
  verification_unavailable: "Vérification temporairement indisponible",
};

export default function VerifyCertificatePage() {
  const { verificationId = "" } = useParams();
  const [result, setResult] = useState<Verification | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    let active = true;
    api<Verification>(`/verify/${encodeURIComponent(verificationId)}`)
      .then((value) => { if (active) setResult(value); })
      .catch(() => { if (active) setError(true); });
    return () => { active = false; };
  }, [verificationId]);

  return (
    <main className="mx-auto flex min-h-screen max-w-xl items-center justify-center px-6 py-12">
      <section className="w-full rounded-2xl border bg-card p-8 shadow-sm">
        <p className="text-sm font-semibold tracking-wide text-muted-foreground">{t("DOCUMIND · VÉRIFICATION DOCUMENTAIRE")}</p>
        <h1 className="mt-3 text-2xl font-semibold">{t("Vérifier une certification")}</h1>
        {!result && !error && <p className="mt-6 text-sm text-muted-foreground">{t("Vérification cryptographique en cours…")}</p>}
        {error && <p role="alert" className="mt-6 text-sm text-destructive">{t("Le service de vérification est indisponible. Réessayez plus tard.")}</p>}
        {result && (
          <div className="mt-6 space-y-4">
            <div className={result.authentic ? "rounded-lg border border-emerald-500/40 bg-emerald-500/5 p-4" : "rounded-lg border p-4"}>
              <p className="font-semibold">{labels[result.status] ?? "Statut de certification inconnu"}</p>
              <p className="mt-1 text-sm text-muted-foreground">Statut technique : {result.status}</p>
            </div>
            {result.authentic && result.metadata && (
              <dl className="grid grid-cols-1 gap-3 text-sm">
                <div><dt className="text-muted-foreground">{t("Document")}</dt><dd className="font-medium">{result.metadata.title ?? "—"}</dd></div>
                <div><dt className="text-muted-foreground">{t("Type")}</dt><dd>{result.metadata.document_type ?? "—"}</dd></div>
                <div><dt className="text-muted-foreground">{t("Version certifiée")}</dt><dd>{result.metadata.version ?? "—"}</dd></div>
                {result.issued_at && <div><dt className="text-muted-foreground">{t("Date de certification")}</dt><dd>{new Date(result.issued_at).toLocaleString()}</dd></div>}
              </dl>
            )}
          </div>
        )}
        <p className="mt-8 text-xs text-muted-foreground">
          {t("Cette vérification confirme l’intégrité du document et du cachet système. Elle ne constitue pas, à elle seule, une signature électronique qualifiée.")}
        </p>
        <Link className="mt-6 inline-block text-sm underline underline-offset-4" to="/">{t("Retour à Doctasens AI")}</Link>
      </section>
    </main>
  );
}
