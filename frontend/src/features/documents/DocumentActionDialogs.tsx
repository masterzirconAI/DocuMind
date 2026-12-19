import { useEffect, useState } from "react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { useMembers } from "@/hooks/queries";
import { useSessionStore } from "@/stores/session";
import { formatBytes } from "@/utils/format";
import { Button, Field, Input, Select, SwitchField, Textarea } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";

/** Reject or put on hold: the reason is mandatory. */
export function ReasonDialog({ docId, kind, onClose, onDone }: { docId: string; kind: "reject" | "hold"; onClose: () => void; onDone: () => void }) {
  const [reason, setReason] = useState("");
  const [days, setDays] = useState("");
  const submit = async () => {
    try {
      await api(`/documents/${docId}/${kind}`, { method: "POST", body: { reason, follow_up_days: days ? Number(days) : null } });
      toast.success(kind === "reject" ? "Document refusé" : "Document mis en attente");
      onDone();
    } catch (e) { toast.error((e as Error).message); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={kind === "reject" ? "Refuser le document" : "Mettre en attente"}
            description="Le motif est obligatoire. Le document apparaîtra dans le filtre « Refusés ou en attente » et sera relancé selon la règle de l'organisation."
            footer={<><Button variant="outline" onClick={onClose}>Annuler</Button><Button variant={kind === "reject" ? "destructive" : "default"} onClick={submit} disabled={reason.trim().length < 3}>Valider</Button></>}>
      <div className="space-y-3">
        <Field label="Motif"><Textarea rows={4} value={reason} onChange={(e) => setReason(e.target.value)} autoFocus /></Field>
        <Field label="Relancer dans (jours)" hint="Laissez vide pour appliquer la règle de relance de l'organisation."><Input type="number" min={1} max={90} value={days} onChange={(e) => setDays(e.target.value)} /></Field>
      </div>
    </Dialog>
  );
}

/** Send to a colleague for information, or ask them for (complementary) information. */
export function RequestDialog({ docId, onClose }: { docId: string; onClose: () => void }) {
  const me = useSessionStore((s) => s.session?.user.id);
  const { data: members = [] } = useMembers();
  const [to, setTo] = useState("");
  const [kind, setKind] = useState<"request" | "info">("request");
  const [message, setMessage] = useState("");
  const [due, setDue] = useState("");
  const submit = async () => {
    try {
      await api(`/documents/${docId}/requests`, { method: "POST", body: { to_user_id: to, kind, message, due_in_days: due ? Number(due) : null } });
      toast.success("Envoyé"); onClose();
    } catch (e) { toast.error((e as Error).message); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Envoyer à un collègue"
            footer={<><Button variant="outline" onClick={onClose}>Annuler</Button><Button onClick={submit} disabled={!to || message.trim().length < 3}>Envoyer</Button></>}>
      <div className="space-y-3">
        <Field label="Destinataire"><Select value={to} onChange={(e) => setTo(e.target.value)}><option value="">Choisir…</option>
          {members.filter((m) => m.user.id !== me).map((m) => <option key={m.user.id} value={m.user.id}>{m.user.full_name}</option>)}</Select></Field>
        <Field label="Objet"><Select value={kind} onChange={(e) => setKind(e.target.value as "request" | "info")}>
          <option value="request">Demande d'information / de complément</option><option value="info">Pour information</option></Select></Field>
        <Field label="Message"><Textarea rows={4} value={message} onChange={(e) => setMessage(e.target.value)} /></Field>
        {kind === "request" && <Field label="Réponse attendue sous (jours)"><Input type="number" min={1} max={60} value={due} onChange={(e) => setDue(e.target.value)} /></Field>}
      </div>
    </Dialog>
  );
}

type Draft = { subject: string; body: string; step: string | null; from_template: boolean; documents: { id: string; title: string }[]; total_size: number;
               attachment_allowed: boolean; link_allowed: boolean; smtp_configured: boolean };

/** Send one or several documents by e-mail, as attachments or as a secure external link. Pre-filled from the workflow step. */
export function MailDialog({ ids, onClose }: { ids: string[]; onClose: () => void }) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const [to, setTo] = useState("");
  const [cc, setCc] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [mode, setMode] = useState<"attachment" | "link">("attachment");
  const [days, setDays] = useState(14);
  const [allowDownload, setAllowDownload] = useState(true);
  const [links, setLinks] = useState<{ email: string; link: string }[]>([]);
  useEffect(() => {
    api<Draft>("/documents/mail-draft", { query: { ids: ids.join(",") } }).then((d) => {
      setDraft(d); setSubject(d.subject); setBody(d.body); setMode(d.attachment_allowed ? "attachment" : "link");
    }).catch((e) => toast.error((e as Error).message));
  }, [ids]);
  const split = (v: string) => v.split(/[,;\s]+/).map((x) => x.trim()).filter(Boolean);
  const send = async () => {
    try {
      const r = await api<{ email_status: string; links: { email: string; link: string }[] }>("/documents/send-mail", { method: "POST", body: {
        document_ids: ids, to: split(to), cc: split(cc), subject, body, mode, expires_in_days: days, allow_download: allowDownload } });
      if (r.email_status === "not_configured") { setLinks(r.links); toast.warning("L'envoi d'e-mails n'est pas configuré : copiez les liens ci-dessous."); }
      else { toast.success("E-mail envoyé"); onClose(); }
    } catch (e) { toast.error((e as Error).message); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`Envoyer par e-mail (${ids.length} document${ids.length > 1 ? "s" : ""})`} size="lg"
            footer={<><Button variant="outline" onClick={onClose}>Fermer</Button><Button onClick={send} disabled={!draft || !split(to).length || !subject.trim()}>Envoyer</Button></>}>
      {!draft ? <p className="text-sm text-muted-foreground">Préparation…</p> : (
        <div className="space-y-3">
          {!draft.smtp_configured && <p className="rounded-md bg-warning/10 p-2 text-xs">L'envoi d'e-mails (SMTP) n'est pas configuré sur la plateforme : seul le partage par lien est possible, à transmettre vous-même.</p>}
          {draft.from_template && <p className="text-xs text-muted-foreground">Message pré-rempli depuis l'étape « {draft.step} » du workflow.</p>}
          <Field label="À (destinataires externes)" hint="Séparez les adresses par des virgules."><Input value={to} onChange={(e) => setTo(e.target.value)} placeholder="client@exemple.fr" /></Field>
          <Field label="Cc"><Input value={cc} onChange={(e) => setCc(e.target.value)} /></Field>
          <Field label="Objet"><Input value={subject} onChange={(e) => setSubject(e.target.value)} /></Field>
          <Field label="Message"><Textarea rows={7} value={body} onChange={(e) => setBody(e.target.value)} /></Field>
          <Field label="Mode d'envoi">
            <Select value={mode} onChange={(e) => setMode(e.target.value as "attachment" | "link")}>
              <option value="attachment" disabled={!draft.attachment_allowed || !draft.smtp_configured}>Pièce jointe ({formatBytes(draft.total_size)}){!draft.attachment_allowed ? " — non autorisé" : ""}</option>
              <option value="link" disabled={!draft.link_allowed}>Lien de partage externe sécurisé{!draft.link_allowed ? " — non autorisé" : ""}</option>
            </Select>
          </Field>
          {mode === "link" && <div className="grid grid-cols-2 gap-3">
            <Field label="Expiration (jours)"><Input type="number" min={1} max={365} value={days} onChange={(e) => setDays(Number(e.target.value))} /></Field>
            <div className="flex items-end"><SwitchField checked={allowDownload} onChange={setAllowDownload} label="Autoriser le téléchargement" /></div></div>}
          {links.length > 0 && <ul className="space-y-1 rounded-md border p-2 text-xs">{links.map((l) => (
            <li key={l.email} className="flex items-center gap-2"><span className="w-40 truncate">{l.email}</span><code className="flex-1 truncate">{l.link}</code>
              <Button size="sm" variant="ghost" onClick={() => { navigator.clipboard.writeText(l.link); toast.success("Copié"); }}>Copier</Button></li>))}</ul>}
        </div>)}
    </Dialog>
  );
}
