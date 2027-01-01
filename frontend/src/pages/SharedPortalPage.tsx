import { useCallback, useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { Download, Eye, FileText, KeyRound, Lock, MessageSquare, Search, Send, ShieldCheck, Tag, X } from "lucide-react";
import { API_BASE } from "@/api/client";
import { formatBytes, formatDateTime } from "@/utils/format";
import { Badge, Button, Card, Input, Select, Spinner } from "@/components/ui/primitives";
import { t } from "@/i18n";

interface Info {
  organisation: string | null; shared_by: string | null; recipient_name: string | null; message: string | null;
  mode: "documents" | "filter"; document_count: number | null; allow_download: boolean; password_required: boolean; expires_at: string;
}
interface Item { id: string; title: string; file_name: string; mime_type: string; file_size: number; page_count: number | null; created_at: string; document_type: string | null }
interface Listing { total: number; types: { id: string; name: string }[]; items: Item[] }

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${API_BASE}/public/shares/${path}`, { ...init, headers: { "content-type": "application/json", ...(init?.headers ?? {}) } });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(body?.error?.message ?? `Erreur ${r.status}`), { status: r.status, code: body?.error?.code });
  return body as T;
}

const MESSAGES: Record<string, string> = {
  share_expired: t("Ce lien a expiré. Demandez un nouveau lien à la personne qui vous l'a envoyé."),
  share_revoked: t("Ce lien a été révoqué par son auteur."),
  not_found: t("Ce lien n'est pas valide."),
};

/** Recipient side of an external share: no account, the link (and optionally a password) gives access. */
export default function SharedPortalPage() {
  const { token = "" } = useParams();
  const [info, setInfo] = useState<Info | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [access, setAccess] = useState<string | null>(null);
  const [password, setPassword] = useState("");
  const [unlockError, setUnlockError] = useState<string | null>(null);
  const [listing, setListing] = useState<Listing | null>(null);
  const [q, setQ] = useState("");
  const [type, setType] = useState("");
  const [preview, setPreview] = useState<Item | null>(null);

  useEffect(() => {
    call<Info>(token).then(setInfo).catch((e) => setError(MESSAGES[e.code] ?? e.message));
  }, [token]);

  const load = useCallback(async () => {
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    if (type) params.set("document_type_id", type);
    try {
      setListing(await call<Listing>(`${token}/documents?${params}`, { headers: access ? { "X-Share-Access": access } : {} }));
    } catch (e) {
      const err = e as Error & { code?: string };
      if (err.code === "share_password_required") setAccess(null);
      else setError(MESSAGES[err.code ?? ""] ?? err.message);
    }
  }, [token, q, type, access]);

  const unlocked = info && (!info.password_required || access);
  useEffect(() => {
    if (!unlocked) return;
    const t = setTimeout(load, 250);
    return () => clearTimeout(t);
  }, [unlocked, load]);
  useEffect(() => {
    if (listing && info?.mode === "documents" && listing.total === 1 && !preview) setPreview(listing.items[0]);
  }, [listing, info, preview]);

  const unlock = async (e: React.FormEvent) => {
    e.preventDefault();
    setUnlockError(null);
    try {
      setAccess((await call<{ access: string }>(`${token}/unlock`, { method: "POST", body: JSON.stringify({ password }) })).access);
    } catch (err) {
      setUnlockError((err as Error & { status?: number }).status === 429 ? "Trop de tentatives : réessayez dans quelques minutes." : t("Mot de passe incorrect."));
    }
  };
  const fileUrl = useMemo(() => (item: Item, download = false) => {
    const p = new URLSearchParams();
    if (download) p.set("download", "true");
    if (access) p.set("access", access);
    return `${API_BASE}/public/shares/${token}/documents/${item.id}/file?${p}`;
  }, [token, access]);

  return (
    <div className="min-h-screen bg-muted/30">
      <header className="border-b bg-card">
        <div className="mx-auto flex max-w-5xl items-center gap-3 px-6 py-4">
          <div className="flex size-9 items-center justify-center rounded-lg bg-primary text-sm font-bold text-primary-foreground">D</div>
          <div className="min-w-0 flex-1">
            <p className="text-sm font-semibold">{info?.organisation ?? t("Filewit AI")}</p>
            <p className="text-xs text-muted-foreground">{t("Documents partagés de façon sécurisée")}</p>
          </div>
          {info && <span className="flex items-center gap-1 text-xs text-muted-foreground"><ShieldCheck className="size-4" /> Accès jusqu'au {formatDateTime(info.expires_at)}</span>}
        </div>
      </header>

      <main className="mx-auto max-w-5xl px-6 py-8">
        {error ? (
          <Card className="mx-auto max-w-md p-8 text-center">
            <Lock className="mx-auto size-8 text-muted-foreground" />
            <p className="mt-3 text-sm">{error}</p>
          </Card>
        ) : !info ? (
          <div className="flex justify-center py-20"><Spinner className="size-6" /></div>
        ) : !unlocked ? (
          <Card className="mx-auto max-w-sm p-6">
            <KeyRound className="size-6 text-primary" />
            <h1 className="mt-3 font-semibold">{info.shared_by} vous a partagé des documents</h1>
            <p className="mt-1 text-sm text-muted-foreground">{t("Ce partage est protégé. Saisissez le mot de passe qui vous a été communiqué.")}</p>
            <form className="mt-4 space-y-3" onSubmit={unlock}>
              <Input type="password" autoFocus value={password} onChange={(e) => setPassword(e.target.value)} aria-label={t("Mot de passe")} />
              {unlockError && <p className="text-sm text-destructive">{unlockError}</p>}
              <Button type="submit" className="w-full" disabled={!password}>{t("Accéder")}</Button>
            </form>
          </Card>
        ) : (
          <div className="space-y-5">
            <div>
              <h1 className="text-xl font-semibold tracking-tight">
                {info.recipient_name ? `Bonjour ${info.recipient_name}, ` : ""}{info.shared_by} vous a partagé {info.mode === "documents" ? `${info.document_count} document${(info.document_count ?? 0) > 1 ? "s" : ""}` : "un espace documentaire"}
              </h1>
              {info.message && <p className="mt-2 rounded-lg border bg-card px-4 py-3 text-sm italic">« {info.message} »</p>}
            </div>
            {(listing?.total ?? 0) > 1 && (
              <div className="flex flex-wrap gap-2">
                <div className="relative min-w-[16rem] flex-1">
                  <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                  <Input className="pl-9" placeholder={t("Rechercher un document…")} value={q} onChange={(e) => setQ(e.target.value)} aria-label={t("Rechercher")} />
                </div>
                {listing && listing.types.length > 1 && (
                  <Select className="w-52" value={type} onChange={(e) => setType(e.target.value)} aria-label={t("Type")}>
                    <option value="">{t("Tous les types")}</option>
                    {listing.types.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                  </Select>
                )}
              </div>
            )}
            <Card className="divide-y">
              {!listing && <div className="flex justify-center p-8"><Spinner className="size-5" /></div>}
              {listing?.items.length === 0 && <p className="p-8 text-center text-sm text-muted-foreground">{t("Aucun document.")}</p>}
              {listing?.items.map((d) => (
                <div key={d.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
                  <FileText className="size-5 shrink-0 text-muted-foreground" />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium">{d.title}</p>
                    <p className="text-xs text-muted-foreground">
                      {d.file_name} · {formatBytes(d.file_size)}{d.page_count ? ` · ${d.page_count} p.` : ""} · {formatDateTime(d.created_at)}
                    </p>
                  </div>
                  {d.document_type && <Badge tone="outline">{d.document_type}</Badge>}
                  <Button size="sm" variant="outline" onClick={() => setPreview(d)}><Eye /> {t("Voir")}</Button>
                  {info.allow_download && <Button size="sm" asChild><a href={fileUrl(d, true)}><Download /> {t("Télécharger")}</a></Button>}
                </div>
              ))}
            </Card>
            {!info.allow_download && <p className="text-xs text-muted-foreground">{t("Consultation en ligne uniquement : le téléchargement n'est pas autorisé pour ce partage.")}</p>}
          </div>
        )}
      </main>

      {preview && (
        <div className="fixed inset-0 z-50 flex flex-col bg-black/70 p-4" role="dialog" aria-label={preview.title}>
          <div className="mx-auto flex w-full max-w-6xl items-center gap-3 rounded-t-lg bg-card px-4 py-2">
            <span className="min-w-0 flex-1 truncate text-sm font-medium">{preview.title}</span>
            {info?.allow_download && <Button size="sm" variant="outline" asChild><a href={fileUrl(preview, true)}><Download /> {t("Télécharger")}</a></Button>}
            <Button size="icon" variant="ghost" aria-label={t("Fermer")} onClick={() => setPreview(null)}><X /></Button>
          </div>
          <div className="mx-auto flex w-full max-w-6xl flex-1 overflow-hidden rounded-b-lg bg-white">
            <iframe title={preview.title} src={`${fileUrl(preview)}${info?.allow_download ? "" : "#toolbar=0"}`} className="min-w-0 flex-1 border-0 bg-white" />
            <CommentsSide token={token} documentId={preview.id} access={access} />
          </div>
        </div>
      )}
    </div>
  );
}


interface Details { title: string; message: string | null; keywords: string[]; comments: { id: string; author_name: string | null; author_email: string; body: string; created_at: string }[] }

/** Right of the viewer: the sender's message, the document's keywords and the comments — the recipient can only comment. */
function CommentsSide({ token, documentId, access }: { token: string; documentId: string; access: string | null }) {
  const [d, setD] = useState<Details | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const headers = useMemo(() => (access ? { "X-Share-Access": access } : undefined), [access]);
  const load = useCallback(() => call<Details>(`${token}/documents/${documentId}/details`, { headers }).then(setD).catch(() => undefined), [token, documentId, headers]);
  useEffect(() => { void load(); }, [load]);
  const send = async () => {
    setBusy(true); setErr(null);
    try { await call(`${token}/documents/${documentId}/comments`, { method: "POST", headers, body: JSON.stringify({ body: text.trim() }) }); setText(""); await load(); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <aside className="hidden w-80 shrink-0 flex-col border-l bg-card text-foreground md:flex" data-testid="share-side">
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
        {d?.message && (
          <div className="rounded-xl border bg-primary/[0.05] p-3">
            <div className="mb-1 text-xs font-semibold text-muted-foreground">{t("Message de l'expéditeur")}</div>
            <p className="whitespace-pre-wrap text-sm">{d.message}</p>
          </div>
        )}
        {!!d?.keywords.length && (
          <div>
            <div className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-muted-foreground"><Tag className="size-3.5" /> {t("Mots clés")}</div>
            <div className="flex flex-wrap gap-1.5">{d.keywords.map((k) => <span key={k} className="rounded-full bg-muted px-2.5 py-1 text-xs">{k}</span>)}</div>
          </div>
        )}
        <div>
          <div className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-muted-foreground"><MessageSquare className="size-3.5" /> {t("Commentaires")} ({d?.comments.length ?? 0})</div>
          <ul className="space-y-2">
            {d?.comments.map((c) => (
              <li key={c.id} className="rounded-lg border p-2.5 text-sm">
                <div className="mb-0.5 text-[11px] text-muted-foreground">{c.author_name ?? c.author_email} · {formatDateTime(c.created_at)}</div>
                <p className="whitespace-pre-wrap">{c.body}</p>
              </li>
            ))}
            {d && !d.comments.length && <li className="text-xs text-muted-foreground">{t("Aucun commentaire pour l'instant.")}</li>}
          </ul>
        </div>
      </div>
      <div className="space-y-2 border-t p-3">
        <textarea value={text} onChange={(e) => setText(e.target.value)} rows={3} maxLength={2000} placeholder={t("Ajouter un commentaire…")}
                  className="w-full resize-none rounded-lg border bg-background px-3 py-2 text-sm outline-none focus:border-primary" data-testid="share-comment" />
        {err && <p className="text-xs text-destructive">{err}</p>}
        <Button size="sm" className="w-full" disabled={!text.trim() || busy} onClick={send} data-testid="share-comment-send"><Send /> {t("Envoyer le commentaire")}</Button>
        <p className="text-[11px] text-muted-foreground">{t("Vous pouvez consulter ce document et le commenter ; l'expéditeur est prévenu.")}</p>
      </div>
    </aside>
  );
}
