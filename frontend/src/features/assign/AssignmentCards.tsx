/** Assignments on a document: the open ones addressed to me (answer here), and the others (status, AI assessment). */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, CheckCheck, Eye, Info, UserRound } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { t } from "@/i18n";
import { useSessionStore } from "@/stores/session";
import { cn, timeAgo } from "@/utils/format";
import { Button } from "@/components/ui/primitives";

interface A {
  id: string; purpose: "validation" | "review" | "information"; purpose_label: string; assignee_kind: "human" | "ai"; assignee: string | null;
  assignee_user_id: string | null; created_by: string | null; instructions: string | null; status: string; decision: string | null;
  comment: string | null; ai_result: { summary?: string; recommendation?: string; by?: string; error?: string } | null; created_at: string; due_at: string | null;
}
const ICON = { validation: CheckCheck, review: Eye, information: Info } as const;
const DECISION: Record<string, string> = { approved: "Approuvé", rejected: "Refusé", commented: "Commenté", acknowledged: "Pris en compte", recommended: "Recommandation IA" };

export function AssignmentCards({ documentId }: { documentId: string }) {
  const me = useSessionStore((s) => s.session?.user.id);
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["assignments", "doc", documentId], queryFn: () => api<A[]>(`/assignments?box=document&document_id=${documentId}`) });
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  if (!q.data?.length) return null;
  const decide = async (a: A, decision: string) => {
    setBusy(true);
    try {
      await api(`/assignments/${a.id}/decision`, { method: "POST", body: { decision, comment: comment || null } });
      setComment(""); toast.success(t("Réponse enregistrée"));
      qc.invalidateQueries({ queryKey: ["assignments"] }); qc.invalidateQueries({ queryKey: ["workspace"] }); qc.invalidateQueries({ queryKey: ["doc-history"] });
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="space-y-2" data-testid="assignment-cards">
      {q.data.map((a) => {
        const Icon = ICON[a.purpose];
        const mine = a.status === "open" && a.assignee_user_id === me;
        return (
          <div key={a.id} className={cn("rounded-lg border p-3 text-xs", mine ? "border-amber-500/40 bg-amber-500/10" : "bg-muted/30")}>
            <div className="flex items-center gap-1.5 font-semibold">
              <Icon className="size-3.5" /> {t(a.purpose_label)}
              <span className="font-normal text-muted-foreground">· {a.assignee_kind === "ai" ? <Bot className="inline size-3" /> : <UserRound className="inline size-3" />} {a.assignee}</span>
              <span className="ml-auto font-normal text-muted-foreground">{a.created_by} · {timeAgo(a.created_at)}</span>
            </div>
            {a.instructions && <p className="mt-1">{a.instructions}</p>}
            {a.decision && <p className="mt-1 font-medium">{t(DECISION[a.decision] ?? a.decision)}{a.comment && ` — ${a.comment}`}</p>}
            {a.ai_result?.summary && <p className="mt-1 whitespace-pre-wrap text-muted-foreground">{a.ai_result.summary}</p>}
            {a.ai_result?.error && <p className="mt-1 text-destructive">{a.ai_result.error}</p>}
            {mine && (
              <div className="mt-2 space-y-2">
                <input value={comment} onChange={(e) => setComment(e.target.value)} placeholder={a.purpose === "validation" ? t("Motif (obligatoire pour refuser)") : t("Commentaire")}
                       className="h-8 w-full rounded-md border bg-background px-2" />
                <div className="flex gap-2">
                  {a.purpose === "validation" && <>
                    <Button size="sm" onClick={() => decide(a, "approved")} loading={busy} data-testid="assignment-approve">{t("Approuver")}</Button>
                    <Button size="sm" variant="outline" onClick={() => decide(a, "rejected")} disabled={busy || !comment.trim()}>{t("Refuser")}</Button>
                  </>}
                  {a.purpose === "review" && <Button size="sm" onClick={() => decide(a, "commented")} loading={busy} disabled={!comment.trim()}>{t("Envoyer ma revue")}</Button>}
                  {a.purpose === "information" && <Button size="sm" onClick={() => decide(a, "acknowledged")} loading={busy}>{t("J'ai pris connaissance")}</Button>}
                </div>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
