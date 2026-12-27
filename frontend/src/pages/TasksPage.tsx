import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Check, Clock, FileText, ListChecks, X } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import type { WorkflowTaskT } from "@/types/api";
import { cn, formatDateTime, timeAgo } from "@/utils/format";
import { Badge, Button, Card, EmptyState, PageHeader, Spinner, Textarea, Tabs } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";

const STATUS: Record<WorkflowTaskT["status"], { label: string; tone: "green" | "red" | "neutral" | "amber" }> = {
  pending: { label: "À traiter", tone: "amber" },
  approved: { label: "Approuvé", tone: "green" },
  rejected: { label: "Refusé", tone: "red" },
  cancelled: { label: "Clos", tone: "neutral" },
};

export default function TasksPage() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [tab, setTab] = useState<"pending" | "done">("pending");
  const { data: tasks = [], isLoading } = useQuery({
    queryKey: ["workflow-tasks", tab], queryFn: () => api<WorkflowTaskT[]>("/workflows/tasks", { query: { status: tab } }),
  });
  const [decision, setDecision] = useState<{ task: WorkflowTaskT; approve: boolean; hold?: boolean } | null>(null);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    if (!decision) return;
    setBusy(true);
    try {
      await api(`/workflows/tasks/${decision.task.id}/decision`, {
        method: "POST", body: { decision: decision.hold ? "hold" : decision.approve ? "approve" : "reject", comment: comment || null },
      });
      toast.success(decision.hold ? "Mis en attente" : decision.approve ? "Approuvé" : "Refusé");
      setDecision(null);
      setComment("");
      qc.invalidateQueries({ queryKey: ["workflow-tasks"] });
      qc.invalidateQueries({ queryKey: ["notifications"] });
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <PageHeader title="Mes tâches" description="Documents qui attendent votre décision dans un circuit de validation." />
      <Tabs value={tab} onChange={setTab} items={[{ value: "pending", label: "À traiter" }, { value: "done", label: "Traitées" }]} />
      {isLoading ? (
        <div className="flex justify-center py-16"><Spinner className="size-6" /></div>
      ) : tasks.length === 0 ? (
        <Card><EmptyState icon={ListChecks} title={tab === "pending" ? "Rien à traiter" : "Aucune décision pour l'instant"}
                          description={tab === "pending" ? "Les documents soumis à votre validation apparaîtront ici." : undefined} /></Card>
      ) : (
        <div className="space-y-3">
          {tasks.map((t) => (
            <Card key={t.id} className={cn("flex flex-wrap items-center gap-4 px-5 py-4", t.overdue && "border-destructive/40")}>
              <FileText className="size-5 shrink-0 text-muted-foreground" />
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  {t.document ? <Link to={`/documents/${t.document.id}`} className="truncate font-medium hover:text-primary hover:underline">{t.document.title}</Link>
                    : <span className="text-muted-foreground">Document supprimé</span>}
                  {t.document?.document_type && <Badge tone="outline">{t.document.document_type}</Badge>}
                  {t.is_escalation && <Badge tone="red"><AlertTriangle className="size-3" /> Escalade</Badge>}
                  {tab === "done" && <Badge tone={STATUS[t.status].tone}>{STATUS[t.status].label}</Badge>}
                </div>
                <p className="mt-0.5 text-xs text-muted-foreground">
                  {t.workflow} · étape {t.step_index + 1}/{t.steps_total} « {t.step_name} » · reçu {timeAgo(t.created_at)}
                </p>
                {t.comment && <p className="mt-1 text-xs italic text-muted-foreground">« {t.comment} »</p>}
              </div>
              {t.due_at && t.status === "pending" && (
                <span className={cn("flex items-center gap-1 text-xs", t.overdue ? "font-medium text-destructive" : "text-muted-foreground")}>
                  <Clock className="size-3.5" /> {t.overdue ? "En retard depuis le " : "Avant le "}{formatDateTime(t.due_at)}
                </span>
              )}
              {t.status === "pending" && t.kind === "assignment" && (
                <div className="flex items-center gap-2"><span className="text-xs text-muted-foreground">Affecté automatiquement</span>
                  <Button size="sm" onClick={() => t.document && navigate(`/documents/${t.document.id}`)}>Traiter le document</Button></div>
              )}
              {t.status === "pending" && t.kind !== "assignment" && (
                <div className="flex gap-2">
                  <Button size="sm" variant="ghost" onClick={() => setDecision({ task: t, approve: false, hold: true })}>Mettre en attente</Button>
                  <Button size="sm" variant="outline" onClick={() => setDecision({ task: t, approve: false })}><X /> Refuser</Button>
                  <Button size="sm" onClick={() => setDecision({ task: t, approve: true })}><Check /> Approuver</Button>
                </div>
              )}
            </Card>
          ))}
        </div>
      )}
      <Dialog open={!!decision} onOpenChange={(o) => !o && setDecision(null)}
              title={decision?.hold ? "Mettre en attente" : decision?.approve ? "Approuver" : "Refuser"}
              footer={<>
                <Button variant="outline" onClick={() => setDecision(null)}>Annuler</Button>
                <Button loading={busy} variant={decision?.approve || decision?.hold ? "default" : "destructive"}
                        disabled={!decision?.approve && !comment.trim()} onClick={submit}>
                  {decision?.hold ? "Mettre en attente" : decision?.approve ? "Approuver" : "Refuser"}
                </Button>
              </>}>
        {decision && (
          <div className="space-y-3 text-sm">
            <p><strong>{decision.task.document?.title}</strong> — {decision.task.workflow}, étape « {decision.task.step_name} »</p>
            <Textarea rows={4} value={comment} onChange={(e) => setComment(e.target.value)} aria-label="Commentaire"
                      placeholder={decision.approve ? "Commentaire (facultatif)" : decision.hold ? "Motif de la mise en attente (obligatoire)" : "Motif du refus (obligatoire)"} />
          </div>
        )}
      </Dialog>
    </div>
  );
}
