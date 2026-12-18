import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Circle, Clock, Play, X } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { useCan } from "@/stores/session";
import type { DocumentDetail, WorkflowDefinition, WorkflowInstanceT } from "@/types/api";
import { cn, formatDateTime } from "@/utils/format";
import { Badge, Button, Select } from "@/components/ui/primitives";

const TONE = { running: "amber", approved: "green", rejected: "red", cancelled: "neutral" } as const;
const LABEL = { running: "En cours", approved: "Approuvé", rejected: "Refusé", cancelled: "Annulé" };

/** Workflows of a document: start a circuit, follow each step and its decisions. */
export function WorkflowPanel({ doc }: { doc: DocumentDetail }) {
  const can = useCan();
  const qc = useQueryClient();
  const { data: instances = [] } = useQuery({
    queryKey: ["doc-workflows", doc.id], queryFn: () => api<WorkflowInstanceT[]>(`/documents/${doc.id}/workflows`),
  });
  const { data: defs = [] } = useQuery({ queryKey: ["workflow-defs"], queryFn: () => api<WorkflowDefinition[]>("/workflows/definitions") });
  const [defId, setDefId] = useState("");
  const [busy, setBusy] = useState(false);
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["doc-workflows", doc.id] });
    qc.invalidateQueries({ queryKey: ["document", doc.id] });
  };
  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    try {
      await fn();
      toast.success(ok);
      refresh();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const running = new Set(instances.filter((i) => i.status === "running").map((i) => i.definition_id));
  const startable = defs.filter((d) => d.is_active && !running.has(d.id));
  const closed = !!doc.deleted_at || ["archived", "rejected"].includes(doc.status);

  return (
    <div className="h-full space-y-4 overflow-y-auto p-4">
      {can("document:update") && !closed && startable.length > 0 && (
        <div className="flex gap-2">
          <Select className="h-8 flex-1 text-xs" value={defId} onChange={(e) => setDefId(e.target.value)} aria-label="Circuit à lancer">
            <option value="">Lancer un circuit…</option>
            {startable.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </Select>
          <Button size="sm" className="h-8" disabled={!defId} loading={busy}
                  onClick={() => run(() => api(`/documents/${doc.id}/workflows`, { method: "POST", body: { definition_id: defId } }), "Circuit lancé")}>
            <Play /> Lancer
          </Button>
        </div>
      )}
      {instances.length === 0 && <p className="py-8 text-center text-sm text-muted-foreground">Aucun circuit sur ce document.</p>}
      {instances.map((inst) => (
        <div key={inst.id} className="rounded-lg border p-3">
          <div className="flex items-center gap-2">
            <span className="text-sm font-semibold">{inst.workflow}</span>
            <Badge tone={TONE[inst.status]}>{LABEL[inst.status]}</Badge>
            {inst.trigger === "automatic" && <Badge tone="outline">auto</Badge>}
            {inst.status === "running" && (
              <Button variant="ghost" size="sm" className="ml-auto h-7 text-xs" disabled={busy}
                      onClick={() => run(() => api(`/workflows/instances/${inst.id}/cancel`, { method: "POST" }), "Circuit annulé")}>
                Annuler
              </Button>
            )}
          </div>
          <p className="mt-0.5 text-[11px] text-muted-foreground">
            Lancé {inst.started_by_name ? `par ${inst.started_by_name} ` : "automatiquement "}le {formatDateTime(inst.created_at)}
          </p>
          <ol className="mt-3 space-y-3">
            {inst.steps.map((s, i) => {
              const tasks = inst.tasks.filter((t) => t.step_index === i);
              const rejected = tasks.some((t) => t.status === "rejected");
              const approved = !rejected && (i < inst.current_step || inst.status === "approved");
              const active = inst.status === "running" && i === inst.current_step;
              return (
                <li key={i} className="flex gap-2">
                  <span className={cn("mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full",
                    approved ? "bg-success/15 text-success" : rejected ? "bg-destructive/10 text-destructive" : active ? "bg-warning/15 text-warning" : "bg-muted text-muted-foreground")}>
                    {approved ? <Check className="size-3" /> : rejected ? <X className="size-3" /> : active ? <Clock className="size-3" /> : <Circle className="size-2" />}
                  </span>
                  <div className="min-w-0 text-xs">
                    <p className="font-medium">{s.name}</p>
                    {tasks.filter((t) => t.status !== "cancelled" || t.decided_at).map((t) => (
                      <p key={t.id} className="text-muted-foreground">
                        {t.assignee_name ?? "—"}{t.is_escalation ? " (escalade)" : ""} :{" "}
                        {t.status === "pending" ? (t.due_at ? `attendu avant le ${formatDateTime(t.due_at)}` : "en attente")
                          : t.status === "approved" ? `approuvé le ${formatDateTime(t.decided_at!)}`
                          : t.status === "rejected" ? `refusé le ${formatDateTime(t.decided_at!)}` : "clos"}
                        {t.comment && <span className="italic"> — « {t.comment} »</span>}
                      </p>
                    ))}
                  </div>
                </li>
              );
            })}
          </ol>
        </div>
      ))}
    </div>
  );
}
