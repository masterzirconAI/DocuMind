import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { CheckCircle2 } from "lucide-react";
import { api } from "@/api/client";
import { Logo } from "@/components/Logo";
import { Button, Card, Field, Input, Spinner } from "@/components/ui/primitives";
import { t } from "@/i18n";

/** Public page reached from an e-mail link: accept an invitation or reset a password. */
export default function SetPasswordPage({ purpose }: { purpose: "invite" | "reset" }) {
  const { token = "" } = useParams();
  const navigate = useNavigate();
  const [info, setInfo] = useState<{ email: string; full_name: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pwd, setPwd] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  useEffect(() => {
    api<{ email: string; full_name: string }>(`/auth/tokens/${encodeURIComponent(token)}`).then(setInfo).catch((e) => setError((e as Error).message));
  }, [token]);
  const submit = async () => {
    if (pwd !== confirm) return setError("Les deux mots de passe ne correspondent pas");
    setBusy(true); setError(null);
    try { await api("/auth/tokens/accept", { method: "POST", body: { token, password: pwd } }); setDone(true); }
    catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="flex min-h-screen items-center justify-center bg-muted/30 p-4">
      <Card className="w-full max-w-md p-8">
        <Logo tone="dark" className="mb-6" />
        {done ? (
          <div className="space-y-4 text-center">
            <CheckCircle2 className="mx-auto size-10 text-success" />
            <h1 className="text-lg font-semibold">{t("Mot de passe enregistré")}</h1>
            <Button className="w-full" onClick={() => navigate("/login")}>{t("Se connecter")}</Button>
          </div>
        ) : !info && !error ? <Spinner /> : !info ? (
          <div className="space-y-4">
            <h1 className="text-lg font-semibold">{t("Lien invalide ou expiré")}</h1>
            <p className="text-sm text-muted-foreground">{purpose === "invite" ? "Demandez à votre administrateur de vous renvoyer une invitation." : "Refaites une demande depuis la page de connexion."}</p>
            <Button asChild variant="outline" className="w-full"><Link to="/login">{t("Retour à la connexion")}</Link></Button>
          </div>
        ) : (
          <div className="space-y-4">
            <div>
              <h1 className="text-lg font-semibold">{purpose === "invite" ? `Bienvenue ${info.full_name.split(" ")[0]}` : "Nouveau mot de passe"}</h1>
              <p className="text-sm text-muted-foreground">{purpose === "invite" ? "Choisissez votre mot de passe pour activer votre compte" : "Choisissez un nouveau mot de passe pour"} <strong>{info.email}</strong>.</p>
            </div>
            <Field label={t("Mot de passe")} hint={t("Au moins 10 caractères, avec majuscule, minuscule, chiffre et symbole.")}>
              <Input type="password" autoComplete="new-password" value={pwd} onChange={(e) => setPwd(e.target.value)} autoFocus />
            </Field>
            <Field label={t("Confirmation")}><Input type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} onKeyDown={(e) => e.key === "Enter" && submit()} /></Field>
            {error && <p className="rounded-md bg-destructive/5 px-3 py-2 text-sm text-destructive" role="alert">{error}</p>}
            <Button className="w-full" loading={busy} disabled={!pwd || !confirm} onClick={submit}>{t("Enregistrer")}</Button>
          </div>
        )}
      </Card>
    </div>
  );
}
