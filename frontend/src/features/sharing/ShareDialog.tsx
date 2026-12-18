import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Check, Copy, Link2, Mail, Share2 } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import type { ExternalShareT } from "@/types/api";
import { formatDateTime } from "@/utils/format";
import { Button, Field, Input, Select, SwitchField, Textarea } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";

export type ShareTarget =
  | { kind: "documents"; documents: { id: string; title: string }[] }
  | { kind: "filter"; filter: { folder_id?: string | null; document_type_id?: string | null; tag?: string | null }; label: string };

/** Share one or several documents (or a live filter) with someone outside the organisation. */
export function ShareDialog({ target, onClose }: { target: ShareTarget | null; onClose: () => void }) {
  const qc = useQueryClient();
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [message, setMessage] = useState("");
  const [days, setDays] = useState(7);
  const [download, setDownload] = useState(true);
  const [usePassword, setUsePassword] = useState(false);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ExternalShareT | null>(null);
  const [copied, setCopied] = useState(false);

  const close = () => {
    setResult(null); setEmail(""); setName(""); setMessage(""); setPassword(""); setUsePassword(false); setCopied(false);
    onClose();
  };
  const submit = async () => {
    if (!target) return;
    setBusy(true);
    try {
      const body = {
        recipient_email: email, recipient_name: name || null, message: message || null, expires_in_days: days,
        allow_download: download, password: usePassword ? password : null,
        ...(target.kind === "documents"
          ? { document_ids: target.documents.map((d) => d.id) }
          : { filter: Object.fromEntries(Object.entries(target.filter).filter(([, v]) => v)) }),
      };
      const r = await api<ExternalShareT>("/shares", { method: "POST", body });
      setResult(r);
      qc.invalidateQueries({ queryKey: ["shares"] });
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const copy = async () => {
    if (!result?.link) return;
    await navigator.clipboard.writeText(result.link).catch(() => undefined);
    setCopied(true);
  };
  const several = target?.kind === "documents" && target.documents.length > 1;

  return (
    <Dialog open={!!target} onOpenChange={(o) => !o && close()} title={result ? "Lien de partage créé" : "Partager à l'extérieur"} size="lg"
            footer={result ? <Button onClick={close}>Terminer</Button> : <>
              <Button variant="outline" onClick={close}>Annuler</Button>
              <Button loading={busy} disabled={!email.includes("@") || (usePassword && password.length < 8)} onClick={submit}><Share2 /> Partager</Button>
            </>}>
      {target && !result && (
        <div className="space-y-4">
          <div className="rounded-lg border bg-muted/40 px-3 py-2 text-sm">
            {target.kind === "documents" ? (
              target.documents.length === 1 ? <>Document : <strong>{target.documents[0].title}</strong></> : (
                <>
                  <strong>{target.documents.length} documents</strong> — le destinataire reçoit une invitation vers un espace où il peut les rechercher et les filtrer.
                  <p className="mt-1 truncate text-xs text-muted-foreground">{target.documents.slice(0, 4).map((d) => d.title).join(" · ")}{target.documents.length > 4 ? " …" : ""}</p>
                </>
              )
            ) : (
              <>Accès par filtre : <strong>{target.label}</strong> — tous les documents publiés correspondants, y compris ceux ajoutés plus tard, jusqu'à l'expiration.</>
            )}
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="E-mail du destinataire"><Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="nom@entreprise.com" /></Field>
            <Field label="Nom (facultatif)"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
          </div>
          <Field label="Message (facultatif)"><Textarea rows={2} value={message} onChange={(e) => setMessage(e.target.value)} /></Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Expiration du lien">
              <Select value={days} onChange={(e) => setDays(Number(e.target.value))}>
                {[1, 3, 7, 14, 30, 90].map((d) => <option key={d} value={d}>{d} jour{d > 1 ? "s" : ""}</option>)}
              </Select>
            </Field>
            <div className="space-y-3 pt-6">
              <SwitchField checked={download} onChange={setDownload} label="Autoriser le téléchargement" />
              <SwitchField checked={usePassword} onChange={setUsePassword} label="Protéger par mot de passe" />
            </div>
          </div>
          {usePassword && (
            <Field label="Mot de passe (8 caractères minimum)" hint="Communiquez-le au destinataire par un autre canal (téléphone, SMS).">
              <Input type="text" autoComplete="off" value={password} onChange={(e) => setPassword(e.target.value)} />
            </Field>
          )}
          {several && <p className="text-xs text-muted-foreground">Chaque consultation et téléchargement est enregistré et visible dans « Partages externes ».</p>}
        </div>
      )}
      {result && (
        <div className="space-y-4 text-sm">
          <p className="flex items-start gap-2">
            <Mail className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
            {result.email_status === "queued"
              ? <>Invitation envoyée par e-mail à <strong>{result.recipient_email}</strong>.</>
              : <>L'e-mail n'est pas configuré sur la plateforme : envoyez vous-même ce lien à <strong>{result.recipient_email}</strong>.</>}
          </p>
          <div className="flex gap-2">
            <div className="flex min-w-0 flex-1 items-center gap-2 rounded-md border bg-muted/40 px-3 font-mono text-xs">
              <Link2 className="size-3.5 shrink-0" /><span className="truncate py-2">{result.link}</span>
            </div>
            <Button variant="outline" onClick={copy}>{copied ? <Check /> : <Copy />} {copied ? "Copié" : "Copier"}</Button>
          </div>
          <p className="text-xs text-muted-foreground">
            Ce lien ne sera plus affiché : copiez-le maintenant. Il expire le {formatDateTime(result.expires_at)}
            {result.password_protected ? " et demande le mot de passe choisi" : ""}. Vous pouvez le révoquer à tout moment.
          </p>
        </div>
      )}
    </Dialog>
  );
}
