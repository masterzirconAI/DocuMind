import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Copy, Download, FileSpreadsheet, Info, Loader2, RefreshCw, Upload, UserPlus, XCircle } from "lucide-react";
import { toast } from "sonner";
import { api, downloadFile } from "@/api/client";
import { Badge, Button } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";
import { cn } from "@/utils/format";

type PlanRow = { row: number; full_name: string; email: string; job_title: string | null; role: string; action: "create" | "update" | "unchanged" | "error"; changes: string[]; message: string | null };
type Result = { row: number; email: string; full_name: string; role: string; status: "created" | "updated" | "skipped" | "failed"; message: string; invitation_link?: string };
type Job = { id: string; file_name: string; status: "pending_review" | "queued" | "running" | "done" | "failed" | "cancelled"; total: number; processed: number;
             created: number; updated: number; skipped: number; failed: number; percent: number; error: string | null;
             planned: Record<"create" | "update" | "unchanged" | "error", number>; plan?: PlanRow[]; results?: Result[] };

const ERRORS: Record<string, string> = {
  invalid_template: "Colonnes introuvables : utilisez le modèle (Nom de l'utilisateur, E-mail, Fonction, Rôle).",
  empty_file: "Le fichier ne contient aucune ligne d'utilisateur.", unsupported_file: "Utilisez le modèle Excel (.xlsx) ou un fichier CSV.",
  unreadable_file: "Ce fichier Excel ne peut pas être lu.", too_many_rows: "2 000 lignes au plus par fichier.", file_too_large: "Le fichier doit faire 5 Mo au plus.",
};
const ACTION = {
  create: { label: "À créer", tone: "green" as const }, update: { label: "À mettre à jour", tone: "amber" as const },
  unchanged: { label: "Inchangé", tone: "neutral" as const }, error: { label: "Erreur", tone: "red" as const },
};
const RESULT = {
  created: { label: "Créé", tone: "green" as const }, updated: { label: "Mis à jour", tone: "amber" as const },
  skipped: { label: "Inchangé", tone: "neutral" as const }, failed: { label: "Échec", tone: "red" as const },
};

/** Import users from the Excel template: analyse → review the planned actions → confirm → live progress. */
export function ImportUsersDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const qc = useQueryClient();
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [invite, setInvite] = useState(true);
  const [job, setJob] = useState<Job | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => { if (!open) { setFile(null); setJob(null); } }, [open]);
  // Live progress while the background import runs.
  useEffect(() => {
    if (!job || !["queued", "running"].includes(job.status)) return;
    const id = window.setInterval(async () => {
      try {
        const j = await api<Job>(`/users/import/jobs/${job.id}`);
        setJob(j);
        if (!["queued", "running"].includes(j.status)) void qc.invalidateQueries({ queryKey: ["members"] });
      } catch { /* next tick */ }
    }, 800);
    return () => window.clearInterval(id);
  }, [job, qc]);

  const analyse = async () => {
    if (!file) return;
    setBusy(true);
    const fd = new FormData();
    fd.append("file", file);
    fd.append("send_invitations", String(invite));
    try { setJob(await api<Job>("/users/import", { method: "POST", body: fd })); }
    catch (e) { toast.error(ERRORS[(e as { code?: string }).code ?? ""] ?? (e as Error).message); }
    finally { setBusy(false); }
  };
  const confirm = async () => {
    if (!job) return;
    setBusy(true);
    try { setJob({ ...(await api<Job>(`/users/import/jobs/${job.id}/confirm`, { method: "POST" })), plan: job.plan }); }
    catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  const cancel = async () => {
    if (job?.status === "pending_review") await api(`/users/import/jobs/${job.id}/cancel`, { method: "POST" }).catch(() => undefined);
    setJob(null);
  };

  const step = !job ? "upload" : job.status === "pending_review" ? "review" : "progress";
  const footer = step === "upload" ? (
    <><Button variant="outline" onClick={() => onOpenChange(false)}>Fermer</Button>
      <Button disabled={!file} loading={busy} onClick={analyse}><RefreshCw className="size-4" /> Analyser le fichier</Button></>
  ) : step === "review" ? (
    <><Button variant="outline" onClick={cancel}>Annuler l'import</Button>
      <Button disabled={!job || job.planned.create + job.planned.update === 0} loading={busy} onClick={confirm}>
        <CheckCircle2 className="size-4" /> Confirmer : {job!.planned.create} création(s), {job!.planned.update} mise(s) à jour
      </Button></>
  ) : (
    <Button onClick={() => onOpenChange(false)} disabled={["queued", "running"].includes(job!.status)}>Terminer</Button>
  );

  return (
    <Dialog open={open} onOpenChange={onOpenChange} size="xl" title="Importer des utilisateurs depuis Excel" footer={footer}
            description={step === "upload" ? "Remplissez le modèle (Nom de l'utilisateur, E-mail, Fonction, Rôle), puis importez-le. Vous verrez le détail des actions avant de valider."
              : step === "review" ? "Vérifiez les actions prévues. Rien n'est créé ni modifié avant votre confirmation."
              : "L'import se déroule en arrière-plan : vous pouvez suivre son avancement ici."}>
      {step === "upload" && (
        <div className="space-y-4" data-testid="import-upload">
          <div className="flex flex-wrap items-center gap-3 rounded-xl border bg-gradient-to-br from-emerald-50 to-teal-50/50 p-4 dark:from-emerald-950/30 dark:to-teal-950/10">
            <span className="flex size-10 items-center justify-center rounded-xl bg-emerald-600 text-white"><FileSpreadsheet className="size-5" /></span>
            <div className="min-w-0 flex-1 text-sm"><div className="font-semibold">Modèle Excel</div>
              <div className="text-xs text-muted-foreground">Quatre colonnes, liste des rôles intégrée (menu déroulant) et mode d'emploi.</div></div>
            <Button variant="outline" onClick={() => downloadFile("/users/import/template", "modele-import-utilisateurs.xlsx")}><Download className="size-4" /> Télécharger le modèle</Button>
          </div>
          <button type="button" onClick={() => fileRef.current?.click()}
                  onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) setFile(f); }}
                  className="flex w-full flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed border-border p-8 text-center transition hover:border-primary/40 hover:bg-primary/[0.03]">
            <Upload className="size-7 text-primary" />
            <span className="text-sm font-medium">{file ? file.name : "Déposez votre fichier ici ou cliquez pour le choisir"}</span>
            <span className="text-xs text-muted-foreground">.xlsx ou .csv, 5 Mo et 2 000 lignes au plus</span>
          </button>
          <input ref={fileRef} type="file" accept=".xlsx,.csv" className="hidden" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={invite} onChange={(e) => setInvite(e.target.checked)} className="size-4 accent-[hsl(var(--primary))]" />
            Envoyer une invitation aux nouvelles personnes (elles choisissent leur mot de passe)</label>
        </div>
      )}

      {step === "review" && job && (
        <div className="space-y-4" data-testid="import-review">
          <div className="grid gap-3 sm:grid-cols-4">
            {(["create", "update", "unchanged", "error"] as const).map((k) => (
              <div key={k} className={cn("rounded-xl border p-3", k === "error" && job.planned.error ? "border-red-200 bg-red-50 dark:border-red-900 dark:bg-red-950/30"
                : k === "update" && job.planned.update ? "border-amber-200 bg-amber-50 dark:border-amber-900 dark:bg-amber-950/30" : "bg-card")}>
                <div className="text-xs text-muted-foreground">{ACTION[k].label}</div>
                <div className="mt-1 text-2xl font-semibold tabular-nums">{job.planned[k]}</div>
              </div>
            ))}
          </div>
          {job.planned.update > 0 && (
            <div className="flex items-start gap-2 rounded-xl border border-amber-300 bg-amber-50 px-3 py-2.5 text-[13px] text-amber-900 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-100" role="alert">
              <AlertTriangle className="mt-0.5 size-4 shrink-0" />
              {job.planned.update} personne(s) existent déjà avec un rôle ou une fonction différents : ils seront remplacés par ceux du fichier.
            </div>
          )}
          {job.planned.error > 0 && (
            <div className="flex items-start gap-2 rounded-xl border border-red-300 bg-red-50 px-3 py-2.5 text-[13px] text-red-900 dark:border-red-900 dark:bg-red-950/40 dark:text-red-100" role="alert">
              <XCircle className="mt-0.5 size-4 shrink-0" />
              {job.planned.error} ligne(s) en erreur seront ignorées. Corrigez le fichier et relancez l'analyse si besoin.
            </div>
          )}
          {job.planned.unchanged > 0 && (
            <div className="flex items-start gap-2 rounded-xl border bg-muted/40 px-3 py-2.5 text-[13px] text-muted-foreground"><Info className="mt-0.5 size-4 shrink-0" />
              {job.planned.unchanged} personne(s) déjà membre(s) et identique(s) au fichier : rien ne change pour elles.</div>
          )}
          <div className="max-h-[340px] overflow-auto rounded-xl border">
            <table className="w-full text-sm">
              <thead className="sticky top-0"><tr><th className="px-3 py-2 text-left">Ligne</th><th className="px-3 py-2 text-left">Personne</th><th className="px-3 py-2 text-left">Rôle</th><th className="px-3 py-2 text-left">Action prévue</th></tr></thead>
              <tbody className="divide-y">
                {job.plan?.map((r) => (
                  <tr key={r.row}>
                    <td className="px-3 py-2 tabular-nums text-muted-foreground">{r.row}</td>
                    <td className="px-3 py-2"><div className="font-medium">{r.full_name || "—"}</div><div className="text-xs text-muted-foreground">{r.email}{r.job_title ? ` · ${r.job_title}` : ""}</div></td>
                    <td className="px-3 py-2 text-xs">{r.role}</td>
                    <td className="px-3 py-2"><Badge tone={ACTION[r.action].tone}>{ACTION[r.action].label}</Badge>
                      {(r.message || r.changes.length > 0) && <div className="mt-1 text-xs text-muted-foreground">{r.message ?? r.changes.join(" · ")}</div>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {step === "progress" && job && (
        <div className="space-y-4" data-testid="import-progress">
          <div className="rounded-2xl border p-4">
            <div className="mb-2 flex items-center justify-between text-sm">
              <span className="inline-flex items-center gap-2 font-medium">
                {["queued", "running"].includes(job.status) ? <Loader2 className="size-4 animate-spin text-primary" /> : job.status === "done" ? <CheckCircle2 className="size-4 text-emerald-600" /> : <XCircle className="size-4 text-destructive" />}
                {job.status === "queued" ? "En attente de démarrage…" : job.status === "running" ? `Import en cours : ${job.processed} / ${job.total}` : job.status === "done" ? "Import terminé" : job.error ?? "Import interrompu"}
              </span>
              <span className="tabular-nums text-muted-foreground">{job.percent} %</span>
            </div>
            <div className="h-2.5 overflow-hidden rounded-full bg-muted"><div className="h-full rounded-full gradient-brand transition-all duration-500" style={{ width: `${Math.max(job.percent, 3)}%` }} /></div>
            <div className="mt-3 flex flex-wrap gap-2 text-xs">
              <Badge tone="green"><UserPlus className="size-3" /> {job.created} créé(s)</Badge><Badge tone="amber">{job.updated} mis à jour</Badge>
              <Badge tone="neutral">{job.skipped} inchangé(s)</Badge><Badge tone="red">{job.failed} en échec</Badge>
            </div>
          </div>
          <div className="max-h-[320px] overflow-auto rounded-xl border">
            <table className="w-full text-sm">
              <tbody className="divide-y">
                {[...(job.results ?? [])].reverse().map((r) => (
                  <tr key={r.row}>
                    <td className="w-14 px-3 py-2 tabular-nums text-muted-foreground">{r.row}</td>
                    <td className="px-3 py-2"><div className="font-medium">{r.full_name}</div><div className="text-xs text-muted-foreground">{r.email}</div></td>
                    <td className="px-3 py-2"><Badge tone={RESULT[r.status].tone}>{RESULT[r.status].label}</Badge><div className="mt-0.5 text-xs text-muted-foreground">{r.message}</div></td>
                    <td className="px-3 py-2 text-right">{r.invitation_link && (
                      <Button size="sm" variant="ghost" onClick={() => { void navigator.clipboard?.writeText(r.invitation_link!); toast.success("Lien d'invitation copié"); }}><Copy className="size-4" /> Lien</Button>)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </Dialog>
  );
}
