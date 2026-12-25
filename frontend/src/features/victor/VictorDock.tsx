import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { ArrowUp, Crosshair, History, Maximize2, MessageSquarePlus, Sparkles, X } from "lucide-react";
import { Spinner } from "@/components/ui/primitives";
import { cn } from "@/utils/format";
import { ActionCard, PendingCard, SUGGESTIONS, useVictorChat } from "@/features/victor/shared";
import { useCanVictor } from "@/features/victor/LaunchVictor";
import { useVictorStore } from "@/stores/victor";

function contextSuggestions(ctx: { entity_type?: string; entity_ids?: string[]; module?: string; suggestions?: string[] } | null): string[] {
  if (!ctx) return SUGGESTIONS.slice(0, 4);
  if (ctx.suggestions?.length) return ctx.suggestions;
  if (ctx.entity_type === "document" && ctx.entity_ids?.length) return [
    "Résume ces documents et signale ce qui manque", "Fais traiter ces documents (classement, OCR, métadonnées)",
    "Ajoute un tag commun à ces documents", "Quels workflows sont en cours sur ces documents ?"];
  if (ctx.entity_type === "document") return [
    "Résume ce document", "Quel est l'état de son workflow et que puis-je faire ?",
    "Extrais les informations importantes de ce document", "Trouve les documents liés à celui-ci"];
  return [`Que puis-je faire dans « ${ctx.module ?? "ce module"} » ?`, "Quelles tâches m'attendent ?",
    "Combien de documents sont en attente de traitement ?", "Fais-moi un rapport des documents par type"];
}

/** Floating launcher on every screen: talk to Victor without leaving the page, with the page / selection as context. */
export function VictorDock() {
  const { pathname } = useLocation();
  const ok = useCanVictor();
  const { open, setOpen, context, prompt, nonce, autoSend, clearContext } = useVictorStore();
  const [text, setText] = useState("");
  const { messages, busy, phase, send, reset, active, updatePending } = useVictorChat();
  const bottom = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth" }); }, [messages.length, phase]);
  useEffect(() => { if (open) input.current?.focus(); }, [open, nonce]);
  useEffect(() => {
    if (!nonce) return;
    if (context) reset();  // a new launch on an item starts a fresh conversation
    if (prompt && autoSend) void send(prompt, setText, context);
    else if (prompt) setText(prompt);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nonce]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [setOpen]);
  if (pathname.startsWith("/victor") || !ok) return null;
  const ask = (q = text) => { setText(""); void send(q, setText, context); };

  return (
    <>
      {open && (
        <div role="dialog" aria-label="Discuter avec Victor" data-testid="victor-dock"
             className="fixed bottom-24 right-5 z-50 flex h-[min(640px,calc(100vh-8rem))] w-[min(440px,calc(100vw-2.5rem))] flex-col overflow-hidden rounded-2xl border border-border/80 bg-card shadow-2xl shadow-indigo-950/25">
          <div className="relative flex items-center gap-3 px-4 py-3 text-white gradient-brand">
            <span className="flex size-9 items-center justify-center rounded-xl bg-white/15 ring-1 ring-inset ring-white/25"><Sparkles className="size-[18px]" /></span>
            <div className="min-w-0 flex-1"><div className="text-sm font-semibold">Victor</div>
              <div className="truncate text-[11px] text-white/80">Orchestre Lina et les agents, avec vos droits</div></div>
            <button type="button" onClick={reset} title="Nouvelle conversation" aria-label="Nouvelle conversation" className="rounded-md p-1.5 hover:bg-white/15"><MessageSquarePlus className="size-4" /></button>
            <Link to="/victor?tab=history" onClick={() => setOpen(false)} title="Historique des traitements" aria-label="Historique des traitements" className="rounded-md p-1.5 hover:bg-white/15"><History className="size-4" /></Link>
            <Link to={active ? `/victor?c=${active}` : "/victor"} onClick={() => setOpen(false)} title="Ouvrir en grand" aria-label="Ouvrir en grand" className="rounded-md p-1.5 hover:bg-white/15"><Maximize2 className="size-4" /></Link>
            <button type="button" onClick={() => setOpen(false)} aria-label="Fermer" className="rounded-md p-1.5 hover:bg-white/15"><X className="size-4" /></button>
          </div>
          {context && (context.label || context.module) && (
            <div className="flex items-center gap-2 border-b bg-primary/5 px-4 py-2 text-xs" data-testid="victor-context">
              <Crosshair className="size-3.5 shrink-0 text-primary" />
              <span className="min-w-0 flex-1 truncate">
                <span className="text-muted-foreground">{context.label ? "Sur" : "Dans"} </span>
                <span className="font-medium">{context.label ?? context.module}</span>
                {context.label && context.module && <span className="text-muted-foreground"> · {context.module}</span>}
              </span>
              <button type="button" onClick={clearContext} aria-label="Retirer le contexte" className="rounded p-0.5 text-muted-foreground hover:text-foreground"><X className="size-3.5" /></button>
            </div>
          )}
          <div className="flex-1 space-y-3 overflow-y-auto bg-muted/20 p-4">
            {messages.length === 0 && (
              <div className="space-y-2">
                <p className="text-sm text-muted-foreground">Bonjour ! Que puis-je faire pour vous ?</p>
                {contextSuggestions(context).map((s) => (
                  <button key={s} type="button" onClick={() => ask(s)} className="block w-full rounded-xl border bg-card px-3 py-2 text-left text-[13px] transition hover:border-primary/40 hover:bg-accent/50">{s}</button>
                ))}
              </div>
            )}
            {messages.map((m) => (
              <div key={m.id} className={cn("flex", m.role === "user" ? "justify-end" : "justify-start")}>
                <div className={cn("max-w-[90%] space-y-2 rounded-2xl px-3.5 py-2 text-[13px]", m.role === "user" ? "gradient-brand text-white" : "border bg-card")}>
                  {m.content && <div className="whitespace-pre-wrap">{m.content}</div>}
                  {(m.meta.actions ?? []).map((a, i) => <ActionCard key={i} a={a} />)}
                  {(m.meta.pending_actions ?? []).map((p) => (
                    <PendingCard key={p.id} messageId={m.id} p={p} onChange={(np) => updatePending(m.id, np)} />))}
                </div>
              </div>
            ))}
            {busy && <div className="flex items-center gap-2 text-xs text-muted-foreground"><Spinner /> {phase ?? "Victor travaille…"}</div>}
            <div ref={bottom} />
          </div>
          <form className="flex gap-2 border-t bg-card p-3" onSubmit={(e) => { e.preventDefault(); ask(); }}>
            <input ref={input} value={text} onChange={(e) => setText(e.target.value)} placeholder="Demandez une tâche ou une information…" maxLength={2000}
                   className="h-10 flex-1 rounded-xl border bg-background px-3 text-sm focus-visible:border-primary focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-primary/10" />
            <button type="submit" disabled={busy || !text.trim()} aria-label="Envoyer"
                    className="flex size-10 items-center justify-center rounded-xl text-white shadow-glow transition gradient-brand disabled:opacity-50"><ArrowUp className="size-4" /></button>
          </form>
        </div>
      )}
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} aria-label="Discuter avec Victor" data-testid="victor-launcher"
              className="group fixed bottom-5 right-5 z-50 flex items-center gap-2 rounded-full py-2 pl-2 pr-4 text-white shadow-lift transition hover:-translate-y-0.5 gradient-brand">
        <span className="relative flex size-10 items-center justify-center rounded-full bg-white/15 ring-1 ring-inset ring-white/30">
          {open ? <X className="size-[18px]" /> : <Sparkles className="size-[18px] transition group-hover:scale-110 group-hover:rotate-12" />}
          {!open && <span className="absolute inset-0 animate-ping rounded-full bg-white/20 [animation-duration:3s] motion-reduce:hidden" aria-hidden="true" />}
          {!open && <span className="absolute -right-0.5 -top-0.5 size-2.5 rounded-full bg-emerald-400 ring-2 ring-indigo-600" aria-hidden="true" />}
        </span>
        <span className="text-left leading-tight"><span className="block text-sm font-semibold">{open ? "Fermer" : "Victor"}</span>
          {!open && <span className="block text-[10px] font-medium text-white/75">Assistant IA</span>}</span>
      </button>
    </>
  );
}
