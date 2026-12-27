import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ArrowDown, ArrowUp, BellRing, CheckCircle2, Clock, Copy, ExternalLink, FileSignature, Link2, Plus, Trash2, XCircle } from "lucide-react";
import { api } from "@/api/client";
import { useMembers } from "@/hooks/queries";
import { act } from "@/lib/act";
import { formatDateTime } from "@/utils/format";
import { Badge, Button, Field, Input, Select, SwitchField, Textarea } from "@/components/ui/primitives";
import { ConfirmDialog, Dialog } from "@/components/ui/overlay";
import { t } from "@/i18n";

export interface SignerOut {
  id: string; position: number; full_name: string; email: string; internal: boolean; is_me: boolean; status: string; awaiting: boolean;
  notified_at: string | null; viewed_at: string | null; signed_at: string | null; declined_at: string | null; decline_reason: string | null; ip_address: string | null;
}
export interface SignatureRequestOut {
  id: string; document_id: string; document_title: string | null; version_number: number; document_sha256: string; title: string; message: string | null;
  sequential: boolean; status: string; created_by: string; created_by_name: string | null; created_at: string; expires_at: string; reminder_days: number;
  completed_at: string | null; signed_version_number: number | null; signed_sha256: string | null; cancelled_reason: string | null;
  signed_count: number; signer_count: number; can_manage: boolean; signers: SignerOut[];
  email_status?: string; links?: { email: string; link: string }[];
}

const STATUS: Record<string, { label: string; tone: "blue" | "green" | "red" | "neutral" | "amber" }> = {
  pending: { label: t("En cours"), tone: "blue" }, completed: { label: t("Signé"), tone: "green" }, declined: { label: t("Refusé"), tone: "red" },
  cancelled: { label: t("Annulé"), tone: "neutral" }, expired: { label: t("Expiré"), tone: "amber" },
};

export function SignatureStatus({ status }: { status: string }) {
  const s = STATUS[status] ?? { label: status, tone: "neutral" as const };
  return <Badge tone={s.tone}>{s.label}</Badge>;
}

type Row = { kind: "member"; user_id: string } | { kind: "external"; email: string; full_name: string };

/** Send the current PDF version for signature to members and/or external people. */
export function SignatureRequestDialog({ docId, docTitle, onClose, onDone }: { docId: string; docTitle: string; onClose: () => void; onDone: () => void }) {
  const { data: members = [] } = useMembers();
  const [title, setTitle] = useState(docTitle);
  const [message, setMessage] = useState("");
  const [rows, setRows] = useState<Row[]>([]);
  const [member, setMember] = useState("");
  const [ext, setExt] = useState({ email: "", full_name: "" });
  const [sequential, setSequential] = useState(false);
  const [days, setDays] = useState(14);
  const [reminder, setReminder] = useState(3);
  const { data: providers } = useQuery({ queryKey: ["esign-providers"], queryFn: () => api<{ docusign: boolean }>("/esign/providers") });
  const [provider, setProvider] = useState<"native" | "docusign">("native");
  const [busy, setBusy] = useState(false);
  const [links, setLinks] = useState<{ email: string; link: string }[] | null>(null);

  const label = (r: Row) => r.kind === "member" ? members.find((m) => m.user.id === r.user_id)?.user.full_name ?? "Membre" : `${r.full_name} <${r.email}>`;
  const move = (i: number, d: -1 | 1) => setRows((rs) => { const n = [...rs]; [n[i], n[i + d]] = [n[i + d], n[i]]; return n; });
  const validEmail = /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(ext.email) && ext.full_name.trim().length > 1;

  const submit = async () => {
    setBusy(true);
    try {
      const out = await api<SignatureRequestOut>(`/documents/${docId}/signatures`, { method: "POST", body: {
        title, message: message || null, sequential, expires_in_days: days, reminder_days: reminder, provider,
        signers: rows.map((r) => (r.kind === "member" ? { user_id: r.user_id } : { email: r.email, full_name: r.full_name })),
      } });
      onDone();
      if (out.links?.length) setLinks(out.links);
      else { toast.success(provider === "docusign" ? "Enveloppe DocuSign envoyée : DocuSign prévient les signataires" : "Demande de signature envoyée"); onClose(); }
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };

  if (links) return <LinksDialog links={links} onClose={onClose} sequential={sequential} />;
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} size="lg" title={t("Demander une signature électronique")}
            description={t("La version actuelle du PDF est envoyée. Une fois toutes les signatures recueillies, la version signée avec son certificat est ajoutée au document.")}
            footer={<><Button variant="outline" onClick={onClose}>{t("Annuler")}</Button><Button onClick={submit} disabled={busy || rows.length === 0 || !title.trim()}><FileSignature /> {t("Envoyer")}</Button></>}>
      <div className="space-y-4">
        <Field label={t("Titre de la demande")}><Input value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
        <Field label="Message aux signataires (facultatif)"><Textarea rows={2} value={message} onChange={(e) => setMessage(e.target.value)} /></Field>

        <div className="space-y-2">
          <p className="text-sm font-medium">{t("Signataires")}</p>
          {rows.length === 0 && <p className="text-xs text-muted-foreground">{t("Ajoutez au moins un signataire : un membre de l'organisation ou une personne externe.")}</p>}
          <ol className="space-y-1">
            {rows.map((r, i) => (
              <li key={i} className="flex items-center gap-2 rounded-md border px-2 py-1.5 text-sm">
                {sequential && <span className="tabular w-5 text-center text-xs text-muted-foreground">{i + 1}</span>}
                <span className="min-w-0 flex-1 truncate">{label(r)}</span>
                <Badge tone={r.kind === "member" ? "blue" : "outline"}>{r.kind === "member" ? "Membre" : t("Externe")}</Badge>
                {sequential && <>
                  <Button size="icon" variant="ghost" aria-label={t("Monter")} disabled={i === 0} onClick={() => move(i, -1)}><ArrowUp /></Button>
                  <Button size="icon" variant="ghost" aria-label={t("Descendre")} disabled={i === rows.length - 1} onClick={() => move(i, 1)}><ArrowDown /></Button>
                </>}
                <Button size="icon" variant="ghost" aria-label={t("Retirer")} onClick={() => setRows((rs) => rs.filter((_, j) => j !== i))}><Trash2 /></Button>
              </li>
            ))}
          </ol>
          <div className="grid gap-2 sm:grid-cols-[1fr_auto]">
            <Select aria-label={t("Ajouter un membre")} value={member} onChange={(e) => setMember(e.target.value)}>
              <option value="">{t("Ajouter un membre…")}</option>
              {members.filter((m) => m.status === "active" && !rows.some((r) => r.kind === "member" && r.user_id === m.user.id))
                .map((m) => <option key={m.user.id} value={m.user.id}>{m.user.full_name} — {m.user.email}</option>)}
            </Select>
            <Button variant="outline" disabled={!member} onClick={() => { setRows((rs) => [...rs, { kind: "member", user_id: member }]); setMember(""); }}><Plus /> {t("Membre")}</Button>
          </div>
          <div className="grid gap-2 sm:grid-cols-[1fr_1fr_auto]">
            <Input aria-label={t("Nom du signataire externe")} placeholder={t("Nom de la personne externe")} value={ext.full_name} onChange={(e) => setExt({ ...ext, full_name: e.target.value })} />
            <Input aria-label={t("E-mail du signataire externe")} type="email" placeholder="e-mail" value={ext.email} onChange={(e) => setExt({ ...ext, email: e.target.value })} />
            <Button variant="outline" disabled={!validEmail} onClick={() => { setRows((rs) => [...rs, { kind: "external", email: ext.email.trim().toLowerCase(), full_name: ext.full_name.trim() }]); setExt({ email: "", full_name: "" }); }}><Plus /> {t("Externe")}</Button>
          </div>
        </div>

        {providers?.docusign && (
          <Field label="Signer avec">
            <Select value={provider} onChange={(e) => setProvider(e.target.value as "native" | "docusign")}>
              <option value="native">Doctasens AI (signature électronique simple)</option>
              <option value="docusign">DocuSign (compte de l'organisation)</option>
            </Select>
          </Field>
        )}
        <SwitchField checked={sequential} onChange={setSequential} label="Signature dans l'ordre (chaque signataire est invité après le précédent)" />
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Délai pour signer (jours)"><Input type="number" min={1} max={90} value={days} onChange={(e) => setDays(Number(e.target.value) || 14)} /></Field>
          <Field label="Relance automatique tous les (jours)" hint="0 = pas de relance. Nécessite l'envoi d'e-mails."><Input type="number" min={0} max={30} value={reminder} onChange={(e) => setReminder(Math.max(0, Number(e.target.value)))} /></Field>
        </div>
        <p className="text-[11px] text-muted-foreground">Niveau : signature électronique simple (eIDAS). Chaque signataire est identifié par un lien personnel ; la date, l'adresse IP et l'empreinte du document sont conservées comme preuve.</p>
      </div>
    </Dialog>
  );
}

export function LinksDialog({ links, onClose, sequential }: { links: { email: string; link: string }[]; onClose: () => void; sequential?: boolean }) {
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={t("Liens de signature")}
            description={`L'envoi d'e-mails n'est pas configuré : transmettez vous-même ces liens personnels.${sequential ? " Les signataires suivants recevront leur lien à leur tour (bouton « Lien » dans l'onglet Signatures)." : ""}`}
            footer={<Button onClick={onClose}>{t("Terminé")}</Button>}>
      <ul className="space-y-2">
        {links.map((l) => (
          <li key={l.email} className="space-y-1">
            <p className="text-sm font-medium">{l.email}</p>
            <div className="flex gap-2"><Input readOnly value={l.link} onFocus={(e) => e.target.select()} className="font-mono text-xs" />
              <Button variant="outline" size="icon" aria-label={t("Copier")} onClick={() => navigator.clipboard.writeText(l.link).then(() => toast.success("Lien copié"))}><Copy /></Button></div>
          </li>
        ))}
      </ul>
    </Dialog>
  );
}

/** A request with its signers and the actions the viewer may take. */
export function SignatureRequestCard({ req, onChanged }: { req: SignatureRequestOut; onChanged: () => void }) {
  const qc = useQueryClient();
  const [links, setLinks] = useState<{ email: string; link: string }[] | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const open = req.status === "pending";
  const getLink = async (s: SignerOut) => {
    const r = await act(() => api<{ link: string }>(`/signatures/${req.id}/signers/${s.id}/link`, { method: "POST" }));
    if (!r) return;
    if (s.is_me) window.location.assign(new URL(r.link).pathname);  // same origin, same tab: no popup blocker
    else setLinks([{ email: s.email, link: r.link }]);
  };
  const remind = async () => {
    const r = await act(() => api<{ email_status: string; links: { email: string; link: string }[] }>(`/signatures/${req.id}/remind`, { method: "POST" }), { qc, keys: [["signatures"]] });
    if (!r) return;
    if (r.links.length) setLinks(r.links); else toast.success("Relance envoyée");
    onChanged();
  };
  return (
    <div className="space-y-2 rounded-lg border p-3">
      <div className="flex flex-wrap items-center gap-2">
        <p className="min-w-0 flex-1 truncate text-sm font-medium">{req.title}</p>
        <SignatureStatus status={req.status} />
      </div>
      <p className="text-xs text-muted-foreground">
        v{req.version_number} · envoyée par {req.created_by_name} le {formatDateTime(req.created_at)} · {req.signed_count}/{req.signer_count} signature(s)
        {open && ` · échéance ${formatDateTime(req.expires_at)}`}{req.sequential && " · dans l'ordre"}
      </p>
      <ul className="space-y-1">
        {req.signers.map((s) => (
          <li key={s.id} className="flex items-center gap-2 text-sm">
            {s.status === "signed" ? <CheckCircle2 className="size-4 shrink-0 text-success" /> : s.status === "declined" ? <XCircle className="size-4 shrink-0 text-destructive" /> : <Clock className={`size-4 shrink-0 ${s.awaiting ? "text-primary" : "text-muted-foreground"}`} />}
            <span className="min-w-0 flex-1 truncate" title={s.email}>{s.full_name}{s.is_me ? " (vous)" : ""}{!s.internal && <span className="text-xs text-muted-foreground"> {t("· externe")}</span>}</span>
            <span className="hidden text-xs text-muted-foreground sm:inline">
              {s.signed_at ? `signé le ${formatDateTime(s.signed_at)}` : s.declined_at ? `refusé : ${s.decline_reason}` : s.awaiting ? (s.viewed_at ? "consulté" : "en attente") : t("à venir")}
            </span>
            {open && s.awaiting && (s.is_me || req.can_manage) && (
              <Button size="sm" variant={s.is_me ? "default" : "ghost"} onClick={() => getLink(s)}>
                {s.is_me ? <><FileSignature /> {t("Signer")}</> : <><Link2 /> {t("Lien")}</>}
              </Button>
            )}
          </li>
        ))}
      </ul>
      {req.status === "completed" && req.signed_version_number && (
        <p className="text-xs text-success">Version signée : v{req.signed_version_number} (certificat inclus en dernière page).</p>
      )}
      {req.cancelled_reason && <p className="text-xs text-muted-foreground">Motif d'annulation : {req.cancelled_reason}</p>}
      {open && req.can_manage && (
        <div className="flex gap-2 pt-1">
          <Button size="sm" variant="outline" onClick={remind}><BellRing /> {t("Relancer")}</Button>
          <Button size="sm" variant="ghost" onClick={() => setCancelling(true)}><XCircle /> {t("Annuler la demande")}</Button>
        </div>
      )}
      {links && <LinksDialog links={links} onClose={() => setLinks(null)} />}
      <ConfirmDialog open={cancelling} onOpenChange={setCancelling} title={t("Annuler la demande de signature ?")}
                     description={t("Les liens envoyés cesseront de fonctionner. Les signatures déjà recueillies restent dans l'historique.")} confirmLabel={t("Annuler la demande")} destructive
                     onConfirm={() => act(() => api(`/signatures/${req.id}/cancel`, { method: "POST", body: { reason: null } }), { ok: t("Demande annulée"), qc, keys: [["signatures"]] }).then(onChanged)} />
    </div>
  );
}

/** Viewer tab: the signature requests of one document. */
export function DocumentSignatures({ docId, docTitle, canRequest, isPdf }: { docId: string; docTitle: string; canRequest: boolean; isPdf: boolean }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["signatures", "doc", docId], queryFn: () => api<SignatureRequestOut[]>(`/documents/${docId}/signatures`) });
  const [asking, setAsking] = useState(false);
  const refresh = () => { qc.invalidateQueries({ queryKey: ["signatures"] }); qc.invalidateQueries({ queryKey: ["document", docId] }); };
  const pending = q.data?.some((r) => r.status === "pending");
  return (
    <div className="space-y-3 p-4">
      {canRequest && (
        <Button size="sm" className="w-full" disabled={!isPdf || pending} onClick={() => setAsking(true)} title={!isPdf ? "Seuls les PDF peuvent être signés" : undefined}>
          <FileSignature /> {t("Demander une signature")}
        </Button>
      )}
      {!isPdf && <p className="text-xs text-muted-foreground">{t("La signature électronique s'applique aux documents PDF.")}</p>}
      {q.data?.length === 0 && <p className="py-6 text-center text-sm text-muted-foreground">{t("Aucune demande de signature pour ce document.")}</p>}
      {q.data?.map((r) => <SignatureRequestCard key={r.id} req={r} onChanged={refresh} />)}
      {asking && <SignatureRequestDialog docId={docId} docTitle={docTitle} onClose={() => setAsking(false)} onDone={refresh} />}
      <a className="flex items-center justify-center gap-1 pt-2 text-xs text-muted-foreground hover:text-foreground" href="/signatures"><ExternalLink className="size-3" /> {t("Toutes mes signatures")}</a>
    </div>
  );
}
