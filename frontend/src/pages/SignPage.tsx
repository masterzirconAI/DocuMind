import { useEffect, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import { CheckCircle2, Clock, Eraser, FileSignature, ShieldCheck, XCircle } from "lucide-react";
import { API_BASE } from "@/api/client";
import { LogoMark } from "@/components/Logo";
import { Badge, Button, Card, Field, Input, Spinner, Textarea } from "@/components/ui/primitives";
import { formatDateTime } from "@/utils/format";
import { t } from "@/i18n";

interface View {
  title: string; message: string | null; status: string; document_title: string; requested_by: string | null;
  expires_at: string; document_sha256: string; consent_text: string; my_turn: boolean;
  signer: { full_name: string; email: string; status: string; signed_at: string | null };
  progress: { full_name: string; status: string; is_me: boolean }[];
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${API_BASE}/public/signatures/${path}`, { ...init, headers: { "content-type": "application/json", ...(init?.headers ?? {}) } });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(body?.error?.message ?? `Erreur ${r.status}`), { status: r.status, code: body?.error?.code });
  return body as T;
}

const CLOSED: Record<string, string> = {
  completed: t("Ce document a été signé par toutes les parties."),
  declined: t("Cette demande de signature a été refusée."),
  cancelled: t("Cette demande de signature a été annulée par son auteur."),
  expired: t("Cette demande de signature a expiré."),
};

/** Signer side: no account — the personal link is the proof of identity (simple electronic signature). */
export default function SignPage() {
  const { token = "" } = useParams();
  const [view, setView] = useState<View | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [fileUrl, setFileUrl] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [consent, setConsent] = useState(false);
  const [drawn, setDrawn] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [declining, setDeclining] = useState(false);
  const [reason, setReason] = useState("");
  const [done, setDone] = useState<"signed" | "declined" | null>(null);

  const load = () =>
    call<View>(token).then((v) => { setView(v); setName((n) => n || v.signer.full_name); }).catch((e) =>
      setError(e.status === 404 ? "Ce lien n'est pas valide, ou il a été remplacé par un lien plus récent (rappel). Utilisez le dernier e-mail reçu." : e.message));
  useEffect(() => { load(); }, [token]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!view) return;
    let url: string | null = null;
    fetch(`${API_BASE}/public/signatures/${token}/file`).then((r) => (r.ok ? r.blob() : null)).then((b) => {
      if (b) { url = URL.createObjectURL(b); setFileUrl(url); }
    });
    return () => { if (url) URL.revokeObjectURL(url); };
  }, [view?.status, token]); // eslint-disable-line react-hooks/exhaustive-deps

  const sign = async () => {
    setFormError(null);
    if (!consent) return setFormError("Cochez la case pour confirmer votre accord.");
    if (name.trim().length < 2) return setFormError("Saisissez votre nom complet.");
    setBusy(true);
    try {
      await call(`${token}/sign`, { method: "POST", body: JSON.stringify({ typed_name: name, consent, signature_image: drawn }) });
      setDone("signed");
    } catch (e) { setFormError((e as Error).message); } finally { setBusy(false); }
  };
  const decline = async () => {
    setBusy(true);
    try {
      await call(`${token}/decline`, { method: "POST", body: JSON.stringify({ reason }) });
      setDone("declined");
    } catch (e) { setFormError((e as Error).message); } finally { setBusy(false); }
  };

  return (
    <div className="min-h-screen bg-muted/30">
      <header className="border-b bg-card">
        <div className="mx-auto flex max-w-6xl items-center gap-3 px-4 py-3 sm:px-6">
          <LogoMark className="size-8" />
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-semibold">{view?.title ?? t("Signature électronique")}</p>
            <p className="truncate text-xs text-muted-foreground">{view?.requested_by ? `Demandée par ${view.requested_by}` : t("Doctasens AI")}</p>
          </div>
          <span className="hidden items-center gap-1 text-xs text-muted-foreground sm:flex"><ShieldCheck className="size-4" /> {t("Lien personnel et sécurisé")}</span>
        </div>
      </header>

      {error ? (
        <Card className="mx-auto mt-10 max-w-lg p-8 text-center"><XCircle className="mx-auto size-10 text-destructive" /><p className="mt-3 text-sm">{error}</p></Card>
      ) : !view ? (
        <div className="flex justify-center py-20"><Spinner className="size-6" /></div>
      ) : done ? (
        <Card className="mx-auto mt-10 max-w-lg p-8 text-center">
          {done === "signed" ? <CheckCircle2 className="mx-auto size-12 text-success" /> : <XCircle className="mx-auto size-12 text-destructive" />}
          <h1 className="mt-3 text-lg font-semibold">{done === "signed" ? "Merci, votre signature est enregistrée" : t("Votre refus a été transmis")}</h1>
          <p className="mt-2 text-sm text-muted-foreground">
            {done === "signed" ? "Lorsque toutes les parties auront signé, la version signée avec son certificat sera conservée par l'émetteur." : t("L'émetteur de la demande en est informé.")}
          </p>
        </Card>
      ) : (
        <main className="mx-auto grid max-w-6xl gap-4 p-3 sm:p-6 lg:grid-cols-[1fr_380px]">
          <Card className="flex h-[55vh] flex-col overflow-hidden lg:h-[calc(100vh-120px)]">
            {fileUrl ? <iframe title={view.document_title} src={`${fileUrl}#view=FitH`} className="h-full w-full border-0 bg-white" /> : <div className="flex flex-1 items-center justify-center"><Spinner className="size-6" /></div>}
          </Card>

          <div className="space-y-4">
            <Card className="space-y-3 p-5">
              <div className="flex items-center gap-2"><FileSignature className="size-5 text-primary" /><h1 className="font-semibold">{view.document_title}</h1></div>
              {view.message && <p className="rounded-md bg-muted/60 p-3 text-sm italic">« {view.message} »</p>}
              <ol className="space-y-1.5 text-sm">
                {view.progress.map((p, i) => (
                  <li key={i} className="flex items-center gap-2">
                    {p.status === "signed" ? <CheckCircle2 className="size-4 text-success" /> : p.status === "declined" ? <XCircle className="size-4 text-destructive" /> : <Clock className="size-4 text-muted-foreground" />}
                    <span className={p.is_me ? "font-medium" : ""}>{p.full_name}{p.is_me ? " (vous)" : ""}</span>
                  </li>
                ))}
              </ol>
              <p className="text-xs text-muted-foreground">À signer avant le {formatDateTime(view.expires_at)}</p>
            </Card>

            {view.status !== "pending" ? (
              <Card className="p-5 text-sm">{CLOSED[view.status] ?? view.status}</Card>
            ) : view.signer.status !== "pending" ? (
              <Card className="p-5 text-sm">Vous avez déjà répondu à cette demande{view.signer.signed_at ? ` (signé le ${formatDateTime(view.signer.signed_at)})` : ""}.</Card>
            ) : !view.my_turn ? (
              <Card className="p-5 text-sm">{t("Les signataires précédents doivent signer avant vous. Vous recevrez un e-mail lorsque ce sera votre tour.")}</Card>
            ) : declining ? (
              <Card className="space-y-3 p-5">
                <Field label={t("Motif du refus")} htmlFor="reason"><Textarea id="reason" rows={3} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
                {formError && <p className="text-xs text-destructive" role="alert">{formError}</p>}
                <div className="flex gap-2">
                  <Button variant="outline" onClick={() => setDeclining(false)}>{t("Retour")}</Button>
                  <Button variant="destructive" disabled={busy || reason.trim().length < 3} onClick={decline}>{t("Refuser de signer")}</Button>
                </div>
              </Card>
            ) : (
              <Card className="space-y-4 p-5">
                <Field label={t("Votre nom complet")} htmlFor="typed"><Input id="typed" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" /></Field>
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between"><span className="text-sm font-medium">{t("Votre signature")} <span className="font-normal text-muted-foreground">(facultatif)</span></span></div>
                  <SignaturePad onChange={setDrawn} />
                </div>
                <label className="flex items-start gap-2 text-xs leading-relaxed">
                  <input type="checkbox" className="mt-0.5 size-4 shrink-0 accent-[hsl(var(--primary))]" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
                  <span>{view.consent_text}</span>
                </label>
                {formError && <p className="text-xs text-destructive" role="alert">{formError}</p>}
                <Button className="w-full" size="lg" disabled={busy} onClick={sign}>{busy ? <Spinner className="size-4" /> : <FileSignature />} Signer le document</Button>
                <button className="w-full text-center text-xs text-muted-foreground underline-offset-2 hover:underline" onClick={() => setDeclining(true)}>{t("Refuser de signer")}</button>
                <div className="flex flex-wrap gap-1 border-t pt-3 text-[11px] text-muted-foreground">
                  <Badge tone="outline">Signature électronique simple (eIDAS)</Badge>
                  <span className="break-all">Empreinte : {view.document_sha256.slice(0, 24)}…</span>
                </div>
              </Card>
            )}
          </div>
        </main>
      )}
    </div>
  );
}

/** Mouse, pen or finger. Exports a cropped transparent PNG (or null when empty). */
function SignaturePad({ onChange }: { onChange: (png: string | null) => void }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const drawing = useRef(false);
  const dirty = useRef(false);

  useEffect(() => {
    const c = canvas.current!;
    const ratio = window.devicePixelRatio || 1;
    c.width = c.offsetWidth * ratio;
    c.height = c.offsetHeight * ratio;
    const ctx = c.getContext("2d")!;
    ctx.scale(ratio, ratio);
    ctx.lineWidth = 2.2;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.strokeStyle = "#1e3a8a";
  }, []);

  const point = (e: React.PointerEvent) => {
    const r = canvas.current!.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top] as const;
  };
  const down = (e: React.PointerEvent) => {
    canvas.current!.setPointerCapture(e.pointerId);
    drawing.current = true;
    const ctx = canvas.current!.getContext("2d")!;
    const [x, y] = point(e);
    ctx.beginPath();
    ctx.moveTo(x, y);
  };
  const move = (e: React.PointerEvent) => {
    if (!drawing.current) return;
    const ctx = canvas.current!.getContext("2d")!;
    const [x, y] = point(e);
    ctx.lineTo(x, y);
    ctx.stroke();
    dirty.current = true;
  };
  const up = () => {
    if (!drawing.current) return;
    drawing.current = false;
    if (dirty.current) onChange(exportPng(canvas.current!));
  };
  const clear = () => {
    const c = canvas.current!;
    c.getContext("2d")!.clearRect(0, 0, c.width, c.height);
    dirty.current = false;
    onChange(null);
  };
  return (
    <div className="relative">
      <canvas ref={canvas} aria-label={t("Zone de signature")} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerLeave={up}
              className="h-32 w-full touch-none rounded-md border border-dashed bg-white" />
      <button type="button" onClick={clear} className="absolute right-2 top-2 flex items-center gap-1 rounded bg-white/90 px-1.5 py-0.5 text-[11px] text-muted-foreground hover:text-foreground">
        <Eraser className="size-3" /> {t("Effacer")}
      </button>
    </div>
  );
}

function exportPng(c: HTMLCanvasElement): string {
  const ctx = c.getContext("2d")!;
  const { data, width, height } = ctx.getImageData(0, 0, c.width, c.height);
  let minX = width, minY = height, maxX = -1, maxY = -1;
  for (let y = 0; y < height; y++)
    for (let x = 0; x < width; x++)
      if (data[(y * width + x) * 4 + 3] > 0) { minX = Math.min(minX, x); maxX = Math.max(maxX, x); minY = Math.min(minY, y); maxY = Math.max(maxY, y); }
  if (maxX < 0) return c.toDataURL("image/png");
  const pad = 6;
  const w = Math.min(width, maxX - minX + pad * 2), h = Math.min(height, maxY - minY + pad * 2);
  const out = document.createElement("canvas");
  const scale = Math.min(1, 900 / w);
  out.width = Math.round(w * scale);
  out.height = Math.round(h * scale);
  out.getContext("2d")!.drawImage(c, Math.max(0, minX - pad), Math.max(0, minY - pad), w, h, 0, 0, out.width, out.height);
  return out.toDataURL("image/png");
}
