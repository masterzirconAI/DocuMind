import { useState } from "react";
import { toast } from "sonner";
import { api, refreshSession } from "@/api/client";
import { Button, Field, Input } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";

/** Shown after a password reset by an administrator or the Pilot: the temporary password must be replaced. */
export function ForcePasswordDialog() {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    if (next !== confirm) return toast.error("Les deux mots de passe ne correspondent pas");
    setBusy(true);
    try {
      await api("/auth/change-password", { method: "POST", body: { current_password: current, new_password: next } });
      toast.success("Mot de passe mis à jour");
      await refreshSession();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open onOpenChange={() => undefined} title="Choisissez un nouveau mot de passe"
            description="Votre mot de passe a été réinitialisé. Remplacez le mot de passe temporaire pour continuer."
            footer={<Button onClick={submit} disabled={busy || !current || next.length < 8}>Enregistrer</Button>}>
      <div className="space-y-3">
        <Field label="Mot de passe temporaire"><Input type="password" value={current} onChange={(e) => setCurrent(e.target.value)} autoComplete="current-password" /></Field>
        <Field label="Nouveau mot de passe" hint="12 caractères minimum, avec majuscule, minuscule, chiffre et symbole."><Input type="password" value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" /></Field>
        <Field label="Confirmation"><Input type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)} autoComplete="new-password" /></Field>
      </div>
    </Dialog>
  );
}
