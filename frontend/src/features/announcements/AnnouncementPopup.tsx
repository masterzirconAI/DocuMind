import { useState } from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Clock, Send, Tag, Check } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { cn } from "@/utils/format";
import { Avatar, Button, Textarea } from "@/components/ui/primitives";
import { look, timeAgo, type Announcement } from "./shared";

const SNOOZE_KEY = "doctasens-announcements-later";
const snoozed = (): string[] => {
  try { return JSON.parse(sessionStorage.getItem(SNOOZE_KEY) ?? "[]"); } catch { return []; }
};

/** Shows pending announcements one at a time, as a pop-up, until each is acknowledged or answered. */
export function AnnouncementPopup() {
  const qc = useQueryClient();
  const [later, setLater] = useState<string[]>(snoozed);
  const [answer, setAnswer] = useState("");
  const [busy, setBusy] = useState(false);
  const { data = [] } = useQuery({
    queryKey: ["announcements", "inbox"], queryFn: () => api<Announcement[]>("/announcements/inbox"),
    refetchInterval: 60_000, refetchOnWindowFocus: true,
  });
  const pending = data.filter((a) => !later.includes(a.id));
  const a = pending[0];
  if (!a) return null;
  const L = look(a);
  const Icon = L.icon;
  const blocking = a.response_required || a.severity === "critical";

  const postpone = () => {
    const next = [...later, a.id];
    setLater(next);
    try { sessionStorage.setItem(SNOOZE_KEY, JSON.stringify(next)); } catch { /* private mode */ }
    setAnswer("");
  };
  const submit = async () => {
    setBusy(true);
    try {
      await api(`/announcements/${a.id}/ack`, { method: "POST", body: { response: answer.trim() || null } });
      if (answer.trim()) toast.success("Réponse envoyée");
      setAnswer("");
      qc.setQueryData<Announcement[]>(["announcements", "inbox"], (old) => (old ?? []).filter((x) => x.id !== a.id));
      qc.invalidateQueries({ queryKey: ["announcements", "received"] });
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <DialogPrimitive.Root open onOpenChange={(o) => !o && !blocking && postpone()}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-[60] bg-slate-950/50 backdrop-blur-sm" />
        <DialogPrimitive.Content
          onInteractOutside={(e) => blocking && e.preventDefault()}
          className="fixed left-1/2 top-1/2 z-[60] w-[calc(100%-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 overflow-hidden rounded-2xl border border-border/80 bg-card shadow-2xl shadow-indigo-950/25 focus:outline-none"
          data-testid="announcement-popup">
          <div className={cn("relative bg-gradient-to-r px-6 pb-5 pt-5 text-white", L.band)}>
            <div className="absolute inset-0 opacity-20 [background-image:radial-gradient(circle_at_85%_-20%,white,transparent_55%)]" aria-hidden="true" />
            <div className="relative flex items-start gap-4">
              <span className="flex size-12 shrink-0 items-center justify-center rounded-2xl bg-white/20 ring-1 ring-white/30 backdrop-blur"><Icon className="size-6" /></span>
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2 text-xs font-medium text-white/85">
                  <span>{L.label}</span>
                  {pending.length > 1 && <span className="rounded-full bg-white/20 px-2 py-0.5">1 sur {pending.length}</span>}
                </div>
                <DialogPrimitive.Title className="mt-1 text-lg font-semibold leading-snug">{a.title}</DialogPrimitive.Title>
              </div>
            </div>
          </div>
          <div className="space-y-4 px-6 py-5">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-muted-foreground">
              {a.author_name && <span className="inline-flex items-center gap-2"><Avatar name={a.author_name} className="size-6 text-[10px] ring-0" /><span className="font-medium text-foreground">{a.author_name}</span></span>}
              <span className="inline-flex items-center gap-1"><Clock className="size-3.5" /> {timeAgo(a.created_at)}</span>
              {a.subject && <span className="inline-flex items-center gap-1 rounded-full bg-muted px-2 py-0.5 font-medium text-foreground"><Tag className="size-3" /> {a.subject}</span>}
            </div>
            <DialogPrimitive.Description asChild>
              <p className="max-h-60 overflow-y-auto whitespace-pre-wrap text-sm leading-relaxed">{a.body}</p>
            </DialogPrimitive.Description>
            {a.response_required && (
              <div className="space-y-1.5">
                <label htmlFor="announcement-answer" className="text-sm font-medium">Votre réponse <span className="text-destructive">*</span></label>
                <Textarea id="announcement-answer" autoFocus rows={3} value={answer} onChange={(e) => setAnswer(e.target.value)}
                          placeholder="Écrivez votre réponse…" maxLength={5000} />
              </div>
            )}
          </div>
          <div className="flex items-center justify-between gap-3 border-t border-border/70 bg-muted/30 px-6 py-3.5">
            <Button variant="ghost" onClick={postpone}>Plus tard</Button>
            {a.response_required
              ? <Button loading={busy} disabled={!answer.trim()} onClick={submit}><Send /> Envoyer ma réponse</Button>
              : <Button loading={busy} onClick={submit}><Check /> J'ai compris</Button>}
          </div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
