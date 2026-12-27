import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BarChart3, Check, Copy, Download, Lock, Pencil, Plus, Share2, Sparkles, Trash2, Users, Wand2, X } from "lucide-react";
import { toast } from "sonner";
import { api, downloadFile } from "@/api/client";
import { act } from "@/lib/act";
import { useDocumentTypes, useFolders } from "@/hooks/queries";
import { useCan } from "@/stores/session";
import { timeAgo } from "@/utils/format";
import { Badge, Button, Card, CardHeader, EmptyState, Field, Input, PageHeader, Select, Spinner, SwitchField, Textarea } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";
import { AudiencePicker, type Audience } from "@/features/AudiencePicker";
import { ReportChart, formatMetric, type ReportDefinitionT, type ReportResult } from "@/features/reports/ReportChart";

interface ReportT {
  id: string; name: string; description: string | null; scope: "personal" | "tenant"; audience: Audience[] | null;
  definition: ReportDefinitionT; pinned: boolean; owner_name: string | null; is_mine: boolean; can_edit: boolean;
  share_status: "none" | "pending" | "approved" | "rejected"; share_comment: string | null; shared_with_me: boolean; updated_at: string;
}
interface Catalogue { documents: Record<string, string>; workflows: Record<string, string>; metadata: { technical_name: string; label: string; numeric: boolean }[] }

const EMPTY: ReportDefinitionT = { source: "documents", filters: {}, group_by: "document_type", split_by: null, metric: "count", metric_field: null, chart: "bar", limit: 20 };
const METRICS = { count: "Nombre", size: "Volume", sum: "Somme d'une métadonnée", avg: "Moyenne d'une métadonnée", duration: "Durée moyenne (jours)" };
const CHARTS = { bar: "Barres", line: "Courbe", pie: "Anneau", table: "Tableau", kpi: "Indicateur" };
const SHARE = { none: null, pending: { label: "Partage en attente de validation", tone: "amber" }, approved: { label: "Partagé", tone: "green" }, rejected: { label: "Partage refusé", tone: "red" } } as const;

export default function ReportsPage() {
  const can = useCan();
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const admin = can("report:administer");
  const { data: reports = [], isLoading } = useQuery({ queryKey: ["reports"], queryFn: () => api<ReportT[]>("/reports") });
  const { data: pending = [] } = useQuery({ queryKey: ["reports-pending"], enabled: admin, queryFn: () => api<ReportT[]>("/reports/pending") });
  const [selected, setSelected] = useState<string | null>(params.get("id"));
  const [editing, setEditing] = useState<ReportT | "new" | null>(null);
  const [aiDraft, setAiDraft] = useState<{ name: string; definition: ReportDefinitionT; explanation: string } | null>(null);
  const [asking, setAsking] = useState<string | null>(null);
  const [askBusy, setAskBusy] = useState(false);
  const [sharing, setSharing] = useState<ReportT | null>(null);
  const tab = params.get("tab") ?? "all";
  const current = reports.find((r) => r.id === selected) ?? null;

  const groups = useMemo(() => ({
    tenant: reports.filter((r) => r.scope === "tenant"),
    mine: reports.filter((r) => r.is_mine && r.scope === "personal"),
    shared: reports.filter((r) => r.shared_with_me),
  }), [reports]);
  useEffect(() => { if (!selected && reports.length) setSelected(reports[0].id); }, [reports, selected]);

  const refresh = () => { qc.invalidateQueries({ queryKey: ["reports"] }); qc.invalidateQueries({ queryKey: ["reports-pending"] }); };
  const remove = (r: ReportT) => act(() => api(`/reports/${r.id}`, { method: "DELETE" }), { ok: "Rapport supprimé" }).then(() => { setSelected(null); refresh(); });
  const duplicate = (r: ReportT) => act(() => api<ReportT>(`/reports/${r.id}/duplicate`, { method: "POST" }), { ok: "Copie créée dans vos rapports" })
    .then((c) => { refresh(); if (c) setSelected(c.id); });
  const decide = (r: ReportT, approve: boolean) => {
    const comment = approve ? null : window.prompt("Motif du refus (communiqué à l'auteur)") ?? null;
    if (!approve && !comment) return;
    act(() => api(`/reports/${r.id}/share-decision`, { method: "POST", body: { approve, comment } }), { ok: approve ? "Partage approuvé" : "Partage refusé" }).then(refresh);
  };

  const Section = ({ title, items, icon: Icon }: { title: string; items: ReportT[]; icon: typeof Lock }) => items.length ? (
    <div>
      <div className="mb-1 flex items-center gap-1.5 px-2 text-[11px] font-semibold text-muted-foreground"><Icon className="size-3" /> {title}</div>
      {items.map((r) => (
        <button key={r.id} onClick={() => { setSelected(r.id); setParams({ id: r.id }, { replace: true }); }}
                className={`flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm ${r.id === selected ? "bg-accent text-accent-foreground" : "hover:bg-muted"}`}>
          <BarChart3 className="size-3.5 shrink-0 opacity-60" /><span className="truncate">{r.name}</span>
          {r.share_status === "pending" && r.is_mine && <span className="ml-auto size-1.5 rounded-full bg-warning" title="En attente de validation" />}
        </button>
      ))}
    </div>) : null;

  return (
    <div>
      <PageHeader title="Reporting" description="Vos rapports, ceux partagés avec vous et les rapports de l'organisation — calculés avec vos droits d'accès."
                  actions={<>
                    {admin && <Button variant={tab === "pending" ? "secondary" : "outline"} onClick={() => setParams(tab === "pending" ? {} : { tab: "pending" })}>
                      À valider {pending.length > 0 && <Badge tone="amber">{pending.length}</Badge>}</Button>}
                    {can("report:create") && <Button variant="outline" onClick={() => setAsking("")}><Wand2 /> Décrire un rapport à l'IA</Button>}
                    {can("report:create") && <Button onClick={() => setEditing("new")}><Plus /> Nouveau rapport</Button>}
                  </>} />
      <Dialog open={asking !== null} onOpenChange={(o) => { if (!o) setAsking(null); }} title="Décrire un rapport à l'IA"
              description="L'IA propose le rapport, calculé avec vos droits ; vous l'ajustez, l'enregistrez puis le partagez si besoin."
              footer={<><Button variant="outline" onClick={() => setAsking(null)}>Annuler</Button>
                <Button loading={askBusy} disabled={!asking?.trim()} onClick={async () => {
                  setAskBusy(true);
                  try { const r = await api<{ name: string; definition: ReportDefinitionT; explanation: string }>("/reports/assist", { method: "POST", body: { request: asking } });
                        setAiDraft(r); setAsking(null); setEditing("new"); if (r.explanation) toast.message(r.explanation); }
                  catch (e) { toast.error((e as Error).message); } finally { setAskBusy(false); } }}><Sparkles /> Proposer</Button></>}>
        <Textarea rows={4} value={asking ?? ""} onChange={(e) => setAsking(e.target.value)} autoFocus
                  placeholder="Ex. « montant total des factures fournisseurs par mois cette année » ou « documents refusés par type »" />
      </Dialog>
      {tab === "pending" && admin ? (
        <Card>
          <CardHeader title="Partages en attente de validation" description="Un rapport créé par un utilisateur n'est visible par les autres qu'après votre validation." />
          {pending.length === 0 ? <EmptyState icon={Check} title="Rien à valider" /> : (
            <ul className="divide-y">
              {pending.map((r) => (
                <li key={r.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
                  <div className="min-w-0 flex-1"><div className="font-medium">{r.name}</div>
                    <div className="text-xs text-muted-foreground">par {r.owner_name} · {timeAgo(r.updated_at)} · {r.audience?.some((a) => a.kind === "tenant") ? "toute l'organisation" : `${r.audience?.length ?? 0} destinataire(s)`}</div></div>
                  <Button size="sm" variant="ghost" onClick={() => { setSelected(r.id); setParams({ id: r.id }); }}>Aperçu</Button>
                  <Button size="sm" variant="outline" onClick={() => decide(r, false)}><X /> Refuser</Button>
                  <Button size="sm" onClick={() => decide(r, true)}><Check /> Approuver</Button>
                </li>
              ))}
            </ul>)}
        </Card>
      ) : isLoading ? <Spinner /> : reports.length === 0 ? (
        <Card><EmptyState icon={BarChart3} title="Aucun rapport" description="Créez un rapport : nombre de documents par type, volumes par mois, montants par fournisseur, délais des workflows…"
                          action={can("report:create") && <Button onClick={() => setEditing("new")}><Plus /> Nouveau rapport</Button>} /></Card>
      ) : (
        <div className="grid gap-5 lg:grid-cols-[240px_1fr]">
          <Card className="h-fit space-y-4 p-2">
            <Section title="Organisation" items={groups.tenant} icon={Users} />
            <Section title="Mes rapports" items={groups.mine} icon={Lock} />
            <Section title="Partagés avec moi" items={groups.shared} icon={Share2} />
          </Card>
          {current && <ReportView report={current} onEdit={() => setEditing(current)} onShare={() => setSharing(current)}
                                  onDelete={() => remove(current)} onDuplicate={() => duplicate(current)} canCreate={can("report:create")} canShare={can("report:share")} admin={admin} />}
        </div>
      )}
      {editing && <ReportEditor report={editing === "new" ? null : editing} admin={admin} initial={editing === "new" ? aiDraft : null}
                                onClose={() => { setEditing(null); setAiDraft(null); }}
                                onSaved={(r) => { refresh(); setSelected(r.id); setEditing(null); setAiDraft(null); }} />}
      {sharing && <ShareDialog report={sharing} admin={admin} onClose={() => setSharing(null)} onSaved={() => { refresh(); setSharing(null); }} />}
    </div>
  );
}

function ReportView({ report, onEdit, onShare, onDelete, onDuplicate, canCreate, canShare, admin }: {
  report: ReportT; onEdit: () => void; onShare: () => void; onDelete: () => void; onDuplicate: () => void; canCreate: boolean; canShare: boolean; admin: boolean;
}) {
  const { data, isFetching } = useQuery({ queryKey: ["report-run", report.id, report.updated_at], queryFn: () => api<ReportResult>(`/reports/${report.id}/run`) });
  const share = SHARE[report.share_status];
  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3 border-b px-5 py-4">
        <div className="min-w-0">
          <h2 className="font-semibold">{report.name}</h2>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            {report.scope === "tenant" ? <Badge tone="blue"><Users className="size-3" /> Organisation</Badge> : report.shared_with_me ? <Badge>Partagé par {report.owner_name}</Badge> : <Badge><Lock className="size-3" /> Personnel</Badge>}
            {share && report.is_mine && <Badge tone={share.tone}>{share.label}</Badge>}
            {report.share_comment && report.is_mine && <span>« {report.share_comment} »</span>}
            {data && <span>Total : <strong className="text-foreground">{formatMetric(data.total, report.definition.metric)}</strong></span>}
            {isFetching && <Spinner className="size-3" />}
          </div>
          {report.description && <p className="mt-1.5 text-sm text-muted-foreground">{report.description}</p>}
        </div>
        <div className="flex flex-wrap gap-1">
          <Button size="sm" variant="ghost" onClick={() => downloadFile(`/reports/${report.id}/export.csv`, `${report.name}.csv`)}><Download /> CSV</Button>
          {canCreate && !report.can_edit && <Button size="sm" variant="ghost" onClick={onDuplicate}><Copy /> Dupliquer</Button>}
          {report.is_mine && report.scope === "personal" && canShare && <Button size="sm" variant="outline" onClick={onShare}><Share2 /> Partager</Button>}
          {report.can_edit && <Button size="sm" variant="outline" onClick={onEdit}><Pencil /> Modifier</Button>}
          {(report.can_edit || (admin && report.scope === "personal")) && <Button size="sm" variant="ghost" onClick={onDelete} aria-label="Supprimer"><Trash2 /></Button>}
        </div>
      </div>
      <div className="p-5">{data ? <ReportChart def={report.definition} result={data} height={340} /> : <Spinner />}</div>
    </Card>
  );
}

function ReportEditor({ report, admin, onClose, onSaved, initial }: { report: ReportT | null; admin: boolean; onClose: () => void; onSaved: (r: ReportT) => void;
                                                         initial?: { name: string; definition: ReportDefinitionT } | null }) {
  const { data: cat } = useQuery({ queryKey: ["report-catalogue"], queryFn: () => api<Catalogue>("/reports/catalogue") });
  const { data: types = [] } = useDocumentTypes();
  const { data: folders = [] } = useFolders();
  const [name, setName] = useState(report?.name ?? initial?.name ?? "");
  const [description, setDescription] = useState(report?.description ?? "");
  const [scope, setScope] = useState<"personal" | "tenant">(report?.scope ?? "personal");
  const [pinned, setPinned] = useState(report?.pinned ?? false);
  const [audience, setAudience] = useState<Audience[]>(report?.scope === "tenant" ? report.audience ?? [] : []);
  const [def, setDef] = useState<ReportDefinitionT>(report?.definition ?? initial?.definition ?? EMPTY);
  const [preview, setPreview] = useState<ReportResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const set = (patch: Partial<ReportDefinitionT>) => setDef((d) => ({ ...d, ...patch }));
  const setFilter = (k: string, v: unknown) => setDef((d) => ({ ...d, filters: { ...d.filters, [k]: v || undefined } }));

  useEffect(() => {
    const t = setTimeout(() => {
      api<ReportResult>("/reports/preview", { method: "POST", body: def }).then((r) => { setPreview(r); setError(null); }).catch((e) => setError((e as Error).message));
    }, 350);
    return () => clearTimeout(t);
  }, [def]);

  const dims = cat ? Object.entries(def.source === "documents" ? cat.documents : cat.workflows) : [];
  const metaDims = def.source === "documents" ? cat?.metadata ?? [] : [];
  const save = async () => {
    const body = { name, description: description || null, scope, definition: def, pinned, audience: scope === "tenant" && audience.length ? audience : null };
    const r = await act(() => report ? api<ReportT>(`/reports/${report.id}`, { method: "PUT", body }) : api<ReportT>("/reports", { method: "POST", body }),
                        { ok: report?.share_status === "approved" && report.scope === "personal" && !admin ? "Enregistré — le partage repasse en validation" : "Rapport enregistré" });
    if (r) onSaved(r);
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={report ? `Modifier « ${report.name} »` : "Nouveau rapport"} size="xl"
            footer={<><Button variant="outline" onClick={onClose}>Annuler</Button><Button onClick={save} disabled={!name.trim() || !!error}>Enregistrer</Button></>}>
      <div className="grid gap-5 lg:grid-cols-[320px_1fr]">
        <div className="space-y-3">
          <Field label="Nom"><Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Ex. : Factures par fournisseur" /></Field>
          <Field label="Description"><Textarea rows={2} value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
          {admin && !report && (
            <Field label="Visibilité">
              <Select value={scope} onChange={(e) => setScope(e.target.value as "personal" | "tenant")}>
                <option value="personal">Personnel</option><option value="tenant">Organisation (lecture seule pour les utilisateurs)</option>
              </Select>
            </Field>)}
          {scope === "tenant" && <Field label="Destinataires" hint="Vide = toute l'organisation."><AudiencePicker value={audience} onChange={setAudience} /></Field>}
          <div className="grid grid-cols-2 gap-2">
            <Field label="Source">
              <Select value={def.source} onChange={(e) => set({ source: e.target.value as ReportDefinitionT["source"], group_by: e.target.value === "workflows" ? "definition" : "document_type", split_by: null, metric: "count", metric_field: null })}>
                <option value="documents">Documents</option><option value="workflows">Workflows</option>
              </Select>
            </Field>
            <Field label="Graphique">
              <Select value={def.chart} onChange={(e) => set({ chart: e.target.value as ReportDefinitionT["chart"] })}>
                {Object.entries(CHARTS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </Select>
            </Field>
          </div>
          <Field label="Regrouper par">
            <Select value={def.group_by} onChange={(e) => set({ group_by: e.target.value })}>
              {dims.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              {metaDims.length > 0 && <optgroup label="Métadonnées">{metaDims.map((m) => <option key={m.technical_name} value={`meta:${m.technical_name}`}>{m.label}</option>)}</optgroup>}
            </Select>
          </Field>
          <Field label="Puis par (optionnel)">
            <Select value={def.split_by ?? ""} onChange={(e) => set({ split_by: e.target.value || null })}>
              <option value="">—</option>
              {dims.filter(([k]) => k !== def.group_by).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              {metaDims.length > 0 && <optgroup label="Métadonnées">{metaDims.map((m) => <option key={m.technical_name} value={`meta:${m.technical_name}`}>{m.label}</option>)}</optgroup>}
            </Select>
          </Field>
          <div className="grid grid-cols-2 gap-2">
            <Field label="Mesure">
              <Select value={def.metric} onChange={(e) => set({ metric: e.target.value as ReportDefinitionT["metric"] })}>
                {Object.entries(METRICS).filter(([k]) => def.source === "workflows" ? ["count", "duration"].includes(k) : k !== "duration").map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </Select>
            </Field>
            {(def.metric === "sum" || def.metric === "avg") ? (
              <Field label="Métadonnée">
                <Select value={def.metric_field ?? ""} onChange={(e) => set({ metric_field: e.target.value || null })}>
                  <option value="">Choisir…</option>
                  {(cat?.metadata ?? []).filter((m) => m.numeric).map((m) => <option key={m.technical_name} value={m.technical_name}>{m.label}</option>)}
                </Select>
              </Field>
            ) : <Field label="Top"><Input type="number" min={1} max={200} value={def.limit} onChange={(e) => set({ limit: Number(e.target.value) || 20 })} /></Field>}
          </div>
          <details className="rounded-md border p-3 text-sm" open={Object.keys(def.filters).length > 0}>
            <summary className="cursor-pointer font-medium">Filtres</summary>
            <div className="mt-3 space-y-2">
              <Select value={String(def.filters.document_type_id ?? "")} onChange={(e) => setFilter("document_type_id", e.target.value)}>
                <option value="">Tous les types</option>{types.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
              </Select>
              <Select value={String(def.filters.folder_id ?? "")} onChange={(e) => setFilter("folder_id", e.target.value)}>
                <option value="">Tous les dossiers</option>{folders.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
              </Select>
              <Select value={String(def.filters.status ?? "")} onChange={(e) => setFilter("status", e.target.value)}>
                <option value="">Tous les statuts</option>
                {["uploaded", "processing", "pending_validation", "published", "rejected", "archived"].map((s) => <option key={s} value={s}>{s}</option>)}
              </Select>
              <div className="grid grid-cols-2 gap-2">
                <Input type="date" value={String(def.filters.created_from ?? "")} onChange={(e) => setFilter("created_from", e.target.value)} aria-label="Du" />
                <Input type="date" value={String(def.filters.created_to ?? "")} onChange={(e) => setFilter("created_to", e.target.value)} aria-label="Au" />
              </div>
              <Input placeholder="Recherche plein texte" value={String(def.filters.q ?? "")} onChange={(e) => setFilter("q", e.target.value)} />
              <SwitchField checked={!!def.filters.mine} onChange={(v) => setFilter("mine", v)} label="Mes documents uniquement" />
              <SwitchField checked={!!def.filters.attention} onChange={(v) => setFilter("attention", v)} label="Refusés ou en attente" />
            </div>
          </details>
          <SwitchField checked={pinned} onChange={setPinned} label="Épingler sur mon tableau de bord" />
        </div>
        <div className="min-w-0 rounded-lg border p-4">
          <div className="mb-2 flex items-center justify-between text-xs text-muted-foreground"><span>Aperçu (avec vos droits)</span>
            {preview?.total != null && <span>Total : <strong className="text-foreground">{formatMetric(preview.total, def.metric)}</strong></span>}</div>
          {error ? <p className="py-10 text-center text-sm text-destructive">{error}</p> : preview ? <ReportChart def={def} result={preview} height={360} /> : <Spinner />}
        </div>
      </div>
    </Dialog>
  );
}

function ShareDialog({ report, admin, onClose, onSaved }: { report: ReportT; admin: boolean; onClose: () => void; onSaved: () => void }) {
  const [audience, setAudience] = useState<Audience[]>(report.audience ?? []);
  const save = (a: Audience[] | null) =>
    act(() => api(`/reports/${report.id}/share`, { method: "PUT", body: { audience: a } }),
        { ok: !a ? "Partage arrêté" : admin ? "Rapport partagé" : "Demande envoyée à l'administrateur pour validation" }).then(onSaved);
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`Partager « ${report.name} »`}
            description={admin ? "En tant qu'administrateur, votre partage est actif immédiatement." : "Le partage sera visible après validation par un administrateur. Chaque destinataire ne verra que les documents auxquels il a accès."}
            footer={<>{report.audience && <Button variant="ghost" onClick={() => save(null)}>Arrêter le partage</Button>}
              <Button variant="outline" onClick={onClose}>Annuler</Button>
              <Button onClick={() => save(audience)} disabled={!audience.length}>{admin ? "Partager" : "Demander la validation"}</Button></>}>
      <AudiencePicker value={audience} onChange={setAudience} allowTenant />
    </Dialog>
  );
}
