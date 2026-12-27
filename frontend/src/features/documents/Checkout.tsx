import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Clock, Lock, LockKeyhole, Settings2, User } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { useInvalidateDocs } from "@/hooks/queries";
import { useCan } from "@/stores/session";
import type { DocumentDetail, DocumentFilters } from "@/types/api";
import { cn, formatDateTime } from "@/utils/format";
import { Button, Field, Input } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";
import { t } from "@/i18n";

export type CheckoutAlert = { id: string; title: string; checked_out_by_name: string | null; checked_out_at: string; hours: number };
export type CheckoutSummary = { alert_hours: number; total: number; overdue: number; mine: number; alerts: CheckoutAlert[]; alerts_count: number };

/** Extracted documents: counts for the built-in filters and the overdue ones I take part in. Refreshed every minute. */
export function useCheckouts() {
  return useQuery({ queryKey: ["checkouts"], queryFn: () => api<CheckoutSummary>("/checkouts"), refetchInterval: 60_000 });
}

export function heldHours(at: string | null | undefined): number {
  return at ? Math.floor((Date.now() - new Date(at).getTime()) / 3_600_000) : 0;
}

export function formatHeld(h: number): string {
  return h >= 48 ? `${Math.floor(h / 24)} j ${h % 24} h` : `${h} h`;
}

/** Built-in technical filters of the document list (always present, cannot be deleted). */
export function CheckoutFilters({ value, onChange }: { value: DocumentFilters["checked_out"]; onChange: (v: DocumentFilters["checked_out"]) => void }) {
  const { data } = useCheckouts();
  const can = useCan();
  const [settings, setSettings] = useState(false);
  const h = data?.alert_hours ?? 48;
  const items = [
    { key: "any" as const, label: t("Extraits (check-out)"), icon: Lock, count: data?.total, tone: "amber" },
    { key: "overdue" as const, label: t("Extraits depuis plus de {h} h", { h }), icon: AlertTriangle, count: data?.overdue, tone: "red" },
    { key: "mine" as const, label: t("Extraits par moi"), icon: User, count: data?.mine, tone: "amber" },
  ];
  return (
    <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label={t("Filtres techniques")}>
      <span className="mr-1 text-xs text-muted-foreground">{t("Filtres techniques")}</span>
      {items.map((i) => {
        const active = value === i.key;
        const alert = i.key === "overdue" && (i.count ?? 0) > 0;
        return (
          <button key={i.key} type="button" onClick={() => onChange(active ? null : i.key)} aria-pressed={active}
                  className={cn("inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-3 py-1 text-xs font-medium transition-colors",
                    active ? "border-primary bg-primary text-primary-foreground"
                      : alert ? "border-destructive/40 bg-destructive/10 text-destructive hover:bg-destructive/15" : "bg-card hover:bg-muted")}>
            <i.icon className="size-3.5" /> {i.label}
            {i.count !== undefined && <span className={cn("rounded-full px-1.5 text-[10px]", active ? "bg-primary-foreground/20" : "bg-muted")}>{i.count}</span>}
          </button>
        );
      })}
      {can("tenant_settings:administer") && (
        <button type="button" className="rounded-full p-1 text-muted-foreground hover:bg-muted hover:text-foreground" aria-label={t("Délai d'alerte des extractions")}
                title={t("Délai d'alerte des extractions")} onClick={() => setSettings(true)}><Settings2 className="size-3.5" /></button>
      )}
      {settings && <AlertDelayDialog current={h} onClose={() => setSettings(false)} />}
    </div>
  );
}

function AlertDelayDialog({ current, onClose }: { current: number; onClose: () => void }) {
  const [hours, setHours] = useState(String(current));
  const [busy, setBusy] = useState(false);
  const qc = useQueryClient();
  const save = async () => {
    setBusy(true);
    try {
      await api("/checkouts/settings", { method: "PUT", body: { alert_hours: Number(hours) } });
      toast.success(t("Délai d'alerte enregistré"));
      qc.invalidateQueries({ queryKey: ["checkouts"] });
      onClose();
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={t("Délai d'alerte des extractions")} size="sm"
            description={t("Au-delà de ce délai, un document extrait (check-out) est signalé en alerte à son créateur, à la personne qui l'a extrait et aux participants (tâches, assignations, discussions en cours), avec une notification par jour.")}
            footer={<><Button variant="outline" onClick={onClose}>{t("Annuler")}</Button><Button loading={busy} onClick={save}>{t("Enregistrer")}</Button></>}>
      <Field label={t("Délai en heures")} hint={t("Entre 1 et 720 h (30 jours). 48 h par défaut.")}>
        <Input type="number" min={1} max={720} value={hours} onChange={(e) => setHours(e.target.value)} suffix="h" />
      </Field>
    </Dialog>
  );
}

/** Banner on the document: who holds it, since when; red past the alert delay. */
export function CheckoutBanner({ doc }: { doc: DocumentDetail }) {
  const { data } = useCheckouts();
  if (!doc.checked_out_by) return null;
  const h = heldHours(doc.checked_out_at);
  const limit = data?.alert_hours ?? 48;
  const overdue = h >= limit;
  return (
    <div role={overdue ? "alert" : "status"} className={cn("flex items-start gap-2 border-b px-4 py-2 text-sm",
      overdue ? "border-destructive/30 bg-destructive/10 text-destructive" : "border-warning/30 bg-warning/10 text-warning")}>
      {overdue ? <AlertTriangle className="mt-0.5 size-4 shrink-0" /> : <LockKeyhole className="mt-0.5 size-4 shrink-0" />}
      <span>
        <strong>{overdue ? t("Extrait depuis plus de {h} h", { h: limit }) : t("Document extrait (check-out)")}</strong>
        {" — "}{t("par")} {doc.checked_out_by_name ?? t("un utilisateur")} {t("depuis le")} {doc.checked_out_at ? formatDateTime(doc.checked_out_at) : ""} ({formatHeld(h)}).
        {overdue ? ` ${t("Pensez à le réintégrer (check-in) : il reste verrouillé pour les autres.")}` : ` ${t("Personne d'autre ne peut le modifier avant sa réintégration.")}`}
      </span>
    </div>
  );
}

/** Check-in: release the lock, optionally with the modified file as a new version. */
export function CheckinDialog({ doc, force, onClose }: { doc: DocumentDetail; force: boolean; onClose: () => void }) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const invalidate = useInvalidateDocs();
  const qc = useQueryClient();
  const submit = async () => {
    setBusy(true);
    const file = fileRef.current?.files?.[0];
    const fd = new FormData();
    if (file) fd.append("file", file);
    if (comment) fd.append("comment", comment);
    try {
      await api(`/documents/${doc.id}/checkin`, { method: "POST", body: fd, query: force ? { force: true } : undefined });
      toast.success(file ? t("Nouvelle version déposée et document réintégré") : t("Document réintégré (check-in)"));
      invalidate();
      qc.invalidateQueries({ queryKey: ["checkouts"] });
      qc.invalidateQueries({ queryKey: ["versions", doc.id] });
      onClose();
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={t("Réintégrer le document (check-in)")} size="sm"
            description={force ? t("Réintégration forcée par un administrateur : le verrou de l'autre utilisateur est levé.") : t("Déposez le fichier modifié pour créer une nouvelle version, ou réintégrez sans changement.")}
            footer={<><Button variant="outline" onClick={onClose}>{t("Annuler")}</Button><Button loading={busy} onClick={submit}>{t("Réintégrer")}</Button></>}>
      <div className="space-y-4">
        {!force && <Field label={t("Fichier modifié")} hint={t("Facultatif : sans fichier, la version actuelle est conservée.")}><Input type="file" ref={fileRef} /></Field>}
        <Field label={t("Commentaire de version")}><Input value={comment} onChange={(e) => setComment(e.target.value)} maxLength={1000} placeholder={t("Ce qui a changé")} /></Field>
      </div>
    </Dialog>
  );
}

/** Home: overdue check-outs I take part in. */
export function CheckoutAlertsCard() {
  const { data } = useCheckouts();
  if (!data?.alerts.length) return null;
  return (
    <div className="mt-6 rounded-xl border border-destructive/30 bg-destructive/5">
      <div className="flex items-center gap-2 border-b border-destructive/20 px-5 py-3">
        <AlertTriangle className="size-4 text-destructive" />
        <h2 className="font-semibold">{t("Documents extraits depuis plus de {h} h", { h: data.alert_hours })}</h2>
        <span className="ml-auto text-xs text-muted-foreground">{t("{n} document(s) où vous intervenez", { n: data.alerts_count })}</span>
      </div>
      <ul className="max-h-64 divide-y divide-destructive/10 overflow-y-auto">
        {data.alerts.map((a) => (
          <li key={a.id}>
            <Link to={`/documents/${a.id}`} className="flex items-center gap-3 px-5 py-2.5 text-sm hover:bg-destructive/10">
              <Lock className="size-4 shrink-0 text-destructive" />
              <span className="min-w-0 flex-1"><span className="block truncate font-medium">{a.title}</span>
                <span className="block truncate text-xs text-muted-foreground">{t("Extrait par")} {a.checked_out_by_name ?? "—"} · {formatDateTime(a.checked_out_at)}</span></span>
              <span className="inline-flex items-center gap-1 text-xs font-medium text-destructive"><Clock className="size-3" /> {formatHeld(a.hours)}</span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
