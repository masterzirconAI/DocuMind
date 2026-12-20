import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Button, Field, Input, Select } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";

export interface ProfileValues {
  email: string;
  full_name: string;
  department: string | null;
  job_title: string | null;
  locale?: string | null;
}

/** Edit a person's identity. Only changed fields are sent; changing the e-mail asks for confirmation first. */
export function UserProfileDialog({ open, initial, canEditEmail, emailHint, onClose, onSave }: {
  open: boolean;
  initial: ProfileValues | null;
  canEditEmail: boolean;
  emailHint?: string;
  onClose: () => void;
  onSave: (changes: Record<string, string | null>) => Promise<unknown>;
}) {
  const [f, setF] = useState<ProfileValues>({ email: "", full_name: "", department: "", job_title: "", locale: "fr" });
  const [confirmEmail, setConfirmEmail] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (initial) setF({ ...initial, department: initial.department ?? "", job_title: initial.job_title ?? "", locale: initial.locale ?? "fr" });
    setConfirmEmail(false);
  }, [initial, open]);

  const changes: Record<string, string | null> = {};
  if (initial) {
    if (f.full_name.trim() && f.full_name.trim() !== initial.full_name) changes.full_name = f.full_name.trim();
    if (canEditEmail && f.email.trim().toLowerCase() !== initial.email) changes.email = f.email.trim().toLowerCase();
    if ((f.department ?? "") !== (initial.department ?? "")) changes.department = f.department ?? "";
    if ((f.job_title ?? "") !== (initial.job_title ?? "")) changes.job_title = f.job_title ?? "";
    if (f.locale && f.locale !== (initial.locale ?? "fr")) changes.locale = f.locale;
  }
  const emailChanged = "email" in changes;
  const validEmail = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(f.email.trim());

  const save = async () => {
    if (emailChanged && !confirmEmail) { setConfirmEmail(true); return; }
    setBusy(true);
    try {
      await onSave(changes);
      toast.success("Informations mises à jour");
      onClose();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()} title={`Informations de ${initial?.full_name ?? ""}`} size="lg"
            footer={<><Button variant="outline" onClick={onClose}>Annuler</Button>
              <Button loading={busy} disabled={!Object.keys(changes).length || !validEmail} variant={confirmEmail ? "destructive" : "default"} onClick={save}>
                {confirmEmail ? "Confirmer le changement d'e-mail" : "Enregistrer"}</Button></>}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Nom complet"><Input value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></Field>
        <Field label="E-mail de connexion" hint={canEditEmail ? emailHint : "Modification réservée à l'administrateur des utilisateurs"}>
          <Input type="email" value={f.email} disabled={!canEditEmail} onChange={(e) => { setF({ ...f, email: e.target.value }); setConfirmEmail(false); }} />
        </Field>
        <Field label="Service"><Input value={f.department ?? ""} onChange={(e) => setF({ ...f, department: e.target.value })} /></Field>
        <Field label="Fonction"><Input value={f.job_title ?? ""} onChange={(e) => setF({ ...f, job_title: e.target.value })} /></Field>
        <Field label="Langue"><Select value={f.locale ?? "fr"} onChange={(e) => setF({ ...f, locale: e.target.value })}>
          <option value="fr">Français</option><option value="en">English</option></Select></Field>
      </div>
      {confirmEmail && (
        <div className="mt-4 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
          La personne se connectera désormais avec <b>{changes.email}</b>. Ses sessions ouvertes seront fermées et
          les deux adresses seront prévenues par e-mail (si l'envoi est configuré).
        </div>
      )}
    </Dialog>
  );
}
