import { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { CheckCircle2, Download, Eye, FileText, MessageSquare, ShieldCheck, X, XCircle } from "lucide-react";
import { API_BASE } from "@/api/client";
import { formatDateTime } from "@/utils/format";
import { Badge, Button, Card, Spinner, Textarea } from "@/components/ui/primitives";

interface Doc { id: string; title: string; file_name: string; mime_type: string; page_count: number | null; document_type: string | null }
interface Info {
  organisation: string | null; sender: string | null; recipient_name: string; purpose: "validation" | "review" | "information"; purpose_label: string;
  instructions: string | null; due_at: string | null; status: string; decision: string | null; comment: string | null; decisions: string[]; expires_at: string;
  workflow_step: { state: string; still_current: boolean; approve: string | null; reject: string | null } | null;
  comments: { at: string; author: string; text: string }[]; documents: Doc[];
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${API_BASE}/public/assignments/${path}`, { ...init, headers: { "content-type": "application/json", ...(init?.headers ?? {}) } });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(body?.error?.message ?? `Erreur ${r.status}`), { status: r.status, code: body?.error?.code });
  return body as T;
}

const DECISION: Record<string, { label: string; icon: typeof CheckCircle2; tone: string }> = {
  approved: { label: "Valider", icon: CheckCircle2, tone: "" }, rejected: { label: "Refuser", icon: XCircle, tone: "destructive" },
  commented: { label: "Envoyer mon avis", icon: MessageSquare, tone: "" }, acknowledged: { label: "J'ai pris connaissance", icon: CheckCircle2, tone: "" },
};
const DONE: Record<string, string> = { approved: "Vous avez validé", rejected: "Vous avez refusé", commented: "Vous avez donné votre avis", acknowledged: "Vous avez pris connaissance" };

/** External person's side of an assignment: no account, a personal link to read, comment and answer. */
export default function ExternalAssignmentPage() {
  const { token = "" } = useParams();
  const [info, setInfo] = useState<Info | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState<Doc | null>(null);
  const [note, setNote] = useState("");
  const [answer, setAnswer] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [flash, setFlash] = useState<string | null>(null);
  const load = useCallback(() => call<Info>(token).then(setInfo).catch((e) => setError(e.message)), [token]);
  useEffect(() => { void load(); }, [load]);

  const comment = async () => {
    setBusy("comment");
    try { await call(`${token}/comments`, { method: "POST", body: JSON.stringify({ text: note }) }); setNote(""); setFlash("Commentaire envoyé"); await load(); }
    catch (e) { setFlash((e as Error).message); } finally { setBusy(null); }
  };
  const decide = async (decision: string) => {
    setBusy(decision);
    try { await call(`${token}/decision`, { method: "POST", body: JSON.stringify({ decision, comment: answer || null }) }); setFlash("Réponse enregistrée, merci."); await load(); }
    catch (e) { setFlash((e as Error).message); } finally { setBusy(null); }
  };
  const file = (d: Doc, download = false) => `${API_BASE}/public/assignments/${token}/documents/${d.id}/file${download ? "?download=true" : ""}`;

  if (error) return <Shell><Card className="p-8 text-center"><p className="font-medium">Lien indisponible</p><p className="mt-2 text-sm text-muted-foreground">{error}</p></Card></Shell>;
  if (!info) return <Shell><div className="p-16 text-center"><Spinner /></div></Shell>;
  const open = info.status === "open";
  return (
    <Shell org={info.organisation}>
      <Card className="p-6">
        <p className="text-sm text-muted-foreground">Bonjour {info.recipient_name},</p>
        <h1 className="mt-1 text-xl font-semibold">{info.sender} vous confie {info.documents.length > 1 ? `${info.documents.length} documents` : "un document"} — {info.purpose_label.toLowerCase()}</h1>
        {info.instructions && <blockquote className="mt-3 rounded-lg border-l-4 border-primary/40 bg-muted/40 px-4 py-2 text-sm">{info.instructions}</blockquote>}
        <p className="mt-3 text-xs text-muted-foreground">Lien personnel valable jusqu'au {formatDateTime(info.expires_at)}{info.due_at ? ` · réponse attendue avant le ${formatDateTime(info.due_at)}` : ""}.</p>
        {info.workflow_step && (
          <p className="mt-2 text-sm">Étape concernée : <b>{info.workflow_step.state}</b>
            {!info.workflow_step.still_current && open && <span className="ml-2 text-amber-700"> (le document a changé d'étape depuis l'envoi)</span>}</p>
        )}
      </Card>

      <Card className="mt-4 divide-y">
        {info.documents.map((d) => (
          <div key={d.id} className="flex flex-wrap items-center gap-3 p-4">
            <FileText className="size-5 text-primary" />
            <div className="min-w-0 flex-1"><p className="truncate font-medium">{d.title}</p>
              <p className="text-xs text-muted-foreground">{d.file_name}{d.document_type ? ` · ${d.document_type}` : ""}{d.page_count ? ` · ${d.page_count} p.` : ""}</p></div>
            <Button size="sm" variant="outline" onClick={() => setPreview(d)}><Eye /> Lire</Button>
            <a href={file(d, true)}><Button size="sm" variant="ghost"><Download /> Télécharger</Button></a>
          </div>
        ))}
      </Card>

      <div className="mt-4 grid gap-4 md:grid-cols-2">
        <Card className="p-5">
          <p className="mb-3 flex items-center gap-2 font-medium"><MessageSquare className="size-4 text-primary" /> Commentaires</p>
          <div className="mb-3 max-h-72 space-y-2 overflow-y-auto">
            {info.comments.length === 0 && <p className="text-sm text-muted-foreground">Aucun commentaire pour l'instant.</p>}
            {info.comments.map((c, i) => <div key={i} className="rounded-lg bg-muted/50 p-3 text-sm"><p className="whitespace-pre-wrap">{c.text}</p>
              <p className="mt-1 text-[11px] text-muted-foreground">{c.author} · {formatDateTime(c.at)}</p></div>)}
          </div>
          {open && <><Textarea rows={3} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Une remarque, une question, une correction à apporter…" />
            <div className="mt-2 flex justify-end"><Button size="sm" onClick={comment} loading={busy === "comment"} disabled={!note.trim()}>Envoyer le commentaire</Button></div></>}
        </Card>
        <Card className="p-5">
          <p className="mb-3 font-medium">Votre réponse</p>
          {open ? (
            <>
              <Textarea rows={3} value={answer} onChange={(e) => setAnswer(e.target.value)}
                        placeholder={info.decisions.includes("rejected") ? "Motif (obligatoire pour refuser)" : "Votre avis (facultatif)"} />
              <div className="mt-3 flex flex-wrap gap-2">
                {info.decisions.map((d) => { const x = DECISION[d]; const Icon = x.icon; return (
                  <Button key={d} variant={x.tone === "destructive" ? "destructive" : "default"} loading={busy === d} onClick={() => decide(d)}
                          disabled={d === "rejected" && !answer.trim()}><Icon /> {x.label}
                    {d === "approved" && info.workflow_step?.approve ? ` (${info.workflow_step.approve})` : ""}{d === "rejected" && info.workflow_step?.reject ? ` (${info.workflow_step.reject})` : ""}</Button>); })}
              </div>
            </>
          ) : (
            <div className="space-y-2 text-sm"><Badge>{DONE[info.decision ?? ""] ?? "Réponse enregistrée"}</Badge>{info.comment && <p className="whitespace-pre-wrap text-muted-foreground">{info.comment}</p>}</div>
          )}
        </Card>
      </div>
      {flash && <p role="status" className="mt-4 text-center text-sm font-medium">{flash}</p>}

      {preview && (
        <div role="dialog" aria-label={preview.title} className="fixed inset-0 z-50 flex flex-col bg-black/70 p-4">
          <div className="mx-auto flex w-full max-w-6xl items-center justify-between rounded-t-lg bg-card px-4 py-2">
            <span className="truncate text-sm font-medium">{preview.title}</span>
            <Button size="sm" variant="ghost" onClick={() => setPreview(null)} aria-label="Fermer"><X /></Button>
          </div>
          <iframe title={preview.title} src={file(preview)} className="mx-auto w-full max-w-6xl flex-1 rounded-b-lg border-0 bg-white" />
        </div>
      )}
    </Shell>
  );
}

function Shell({ children, org }: { children: React.ReactNode; org?: string | null }) {
  return (
    <div className="min-h-screen bg-muted/30">
      <header className="border-b bg-card"><div className="mx-auto flex max-w-4xl items-center justify-between px-4 py-3">
        <span className="font-semibold">{org ?? "Doctasens AI"}</span>
        <span className="flex items-center gap-1.5 text-xs text-muted-foreground"><ShieldCheck className="size-4" /> Lien personnel et sécurisé</span>
      </div></header>
      <main className="mx-auto max-w-4xl px-4 py-6">{children}</main>
    </div>
  );
}
