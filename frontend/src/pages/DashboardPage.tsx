import { LaunchVictor } from "@/features/victor/LaunchVictor";
import { PendingForMe, PinnedReports } from "@/features/home/PendingForMe";
import { CheckoutAlertsCard } from "@/features/documents/Checkout";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Area, AreaChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import {
  AlertTriangle, CheckCircle2, ClipboardCheck, FileImage, FileSpreadsheet, FileText, FolderKanban, HardDrive, MessageSquareText, Search, Shapes, Timer, Upload, Users,
} from "lucide-react";
import { useDashboard, useDocuments } from "@/hooks/queries";
import { useFeatures } from "@/hooks/features";
import { useCan, useSessionStore } from "@/stores/session";
import { Card, CardHeader, Skeleton } from "@/components/ui/primitives";
import { DocumentStatusBadge } from "@/components/StatusBadge";
import { cn, formatBytes, timeAgo } from "@/utils/format";
import { t } from "@/i18n";

const lang = () => (document.documentElement.lang || "fr").startsWith("en") ? "en-GB" : "fr-FR";

function greeting(name: string) {
  const h = new Date().getHours();
  if (h >= 18 || h < 5) return t("Bonsoir {name}", { name });
  return t("Bonjour {name}", { name });
}

/** A file icon whose colour tells the format at a glance. */
function FileBadge({ ext }: { ext?: string }) {
  const e = (ext ?? "").toLowerCase();
  const [Icon, tone] = ["xlsx", "xls", "csv", "ods"].includes(e) ? [FileSpreadsheet, "bg-emerald-500/10 text-emerald-600"]
    : ["png", "jpg", "jpeg", "tif", "tiff", "gif", "webp"].includes(e) ? [FileImage, "bg-violet-500/10 text-violet-600"]
    : ["doc", "docx", "odt", "rtf"].includes(e) ? [FileText, "bg-sky-500/10 text-sky-600"]
    : [FileText, "bg-rose-500/10 text-rose-600"];
  return <span className={cn("flex size-9 shrink-0 items-center justify-center rounded-lg", tone)}><Icon className="size-[18px]" /></span>;
}

function Meter({ value }: { value: number }) {
  return (
    <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-muted" role="presentation">
      <div className={cn("h-full rounded-full", value > 90 ? "bg-destructive" : value > 75 ? "bg-warning" : "bg-primary")} style={{ width: `${Math.max(2, value)}%` }} />
    </div>
  );
}

function Stat({ icon: Icon, tone, label, value, sub, to, meter }: {
  icon: typeof FileText; tone: string; label: string; value: string | number; sub?: string; to?: string; meter?: number | null;
}) {
  const body = (
    <div className="group flex h-full items-start gap-3.5 p-5 transition-colors hover:bg-muted/40">
      <span className={cn("flex size-10 shrink-0 items-center justify-center rounded-xl", tone)}><Icon className="size-5" /></span>
      <div className="min-w-0 flex-1">
        <div className="text-[13px] text-muted-foreground">{label}</div>
        <div className="tabular text-2xl font-semibold tracking-tight">{value}</div>
        {meter != null && <Meter value={meter} />}
        {sub && <div className="mt-1 text-xs text-muted-foreground">{sub}</div>}
      </div>
    </div>
  );
  return to ? <Link to={to} className="block h-full">{body}</Link> : body;
}

export default function DashboardPage() {
  const user = useSessionStore((s) => s.session?.user);
  const tenant = useSessionStore((s) => s.session?.tenant);
  const can = useCan();
  const hasModule = useFeatures();
  const navigate = useNavigate();
  const location = useLocation();
  useEffect(() => {
    if ((location.state as { welcomeDemo?: boolean } | null)?.welcomeDemo) {
      toast.success(t("Votre espace de démo est prêt"), {
        description: t("Vous en êtes l'administrateur. Importez vos premiers documents pour voir l'IA les classer."), duration: 8000 });
      navigate(location.pathname, { replace: true, state: null });
    }
  }, [location.state, location.pathname, navigate]);
  const [q, setQ] = useState("");
  const { data, isLoading } = useDashboard();
  const recent = useDocuments({ page_size: 6, sort: "created_at", order: "desc" });

  const storagePct = data?.storage_quota_bytes ? Math.min(100, (data.storage_bytes / data.storage_quota_bytes) * 100) : null;
  const usersPct = data?.users_quota ? Math.min(100, (data.users / data.users_quota) * 100) : null;
  const firstName = user?.full_name.split(" ")[0] ?? "";
  const onlyUnclassified = !!data && data.by_type.length === 1 && /non class/i.test(data.by_type[0].name);

  const summary = (() => {
    if (!data) return "";
    const parts: string[] = [];
    if (data.pending_validation) parts.push(t("{n} document(s) attendent une validation", { n: data.pending_validation }));
    if (data.failed_jobs) parts.push(t("{n} traitement(s) à reprendre", { n: data.failed_jobs }));
    if (data.by_status.processing) parts.push(t("{n} en cours d'analyse", { n: data.by_status.processing }));
    return parts.length ? `${parts.join(" · ")}.` : t("Tout est à jour : rien ne vous attend pour l'instant.");
  })();

  const actions = [
    { to: "/documents?upload=1", icon: Upload, title: t("Déposer"), text: t("PDF, scans, Office : l'analyse est automatique"), show: can("document:create") },
    { to: "/lina", icon: MessageSquareText, title: t("Demander à Lina"), text: t("Posez une question à vos documents"), show: hasModule("lina") },
    { to: "/validation", icon: ClipboardCheck, title: t("Valider"), text: t("Vérifier ce que l'IA a proposé"), badge: data?.pending_validation, show: can("document:update") },
    { to: "/projects", icon: FolderKanban, title: t("Projets"), text: t("Suivre l'avancement et les risques"), show: hasModule("projects") },
  ].filter((a) => a.show !== false);

  return (
    <div className="space-y-6">
      {/* ---------------------------------------------------------------- welcome */}
      <section className="relative overflow-hidden rounded-2xl bg-sidebar px-6 py-7 text-sidebar-foreground sm:px-8" data-testid="welcome">
        <div className="absolute inset-0 opacity-[0.12] [background-image:radial-gradient(circle_at_1px_1px,white_1px,transparent_0)] [background-size:20px_20px]" />
        <div className="absolute -right-24 -top-28 size-80 rounded-full bg-blue-500/30 blur-3xl" />
        <div className="relative grid gap-6 lg:grid-cols-[1fr_minmax(280px,380px)] lg:items-end">
          <div>
            <p className="text-sm text-blue-200/80 first-letter:uppercase">
              {new Date().toLocaleDateString(lang(), { weekday: "long", day: "numeric", month: "long" })}{tenant ? ` · ${tenant.name}` : ""}
            </p>
            <h1 className="mt-1 text-3xl font-semibold tracking-tight text-white">{greeting(firstName)}</h1>
            <p className="mt-2 max-w-xl text-[15px] text-sidebar-foreground/80">{isLoading ? "…" : summary}</p>
            <LaunchVictor className="mt-4 border-white/25 bg-white/10 from-transparent via-transparent to-transparent text-white hover:border-white/50 hover:bg-white/15" label={t("Demander à Victor")}
                          context={{ module: t("Tableau de bord"), suggestions: ["Qu'est-ce qui m'attend aujourd'hui ?", "Résume l'activité documentaire de la semaine", "Quels documents sont en attente de traitement ?", "Fais un rapport des documents par type ce mois-ci"] }} />
          </div>
          <form onSubmit={(e) => { e.preventDefault(); if (q.trim()) navigate(`/documents?q=${encodeURIComponent(q.trim())}&sort=relevance`); }} role="search">
            <label className="flex h-12 items-center gap-3 rounded-xl bg-white px-4 text-foreground shadow-lg shadow-black/20 focus-within:ring-4 focus-within:ring-blue-400/30">
              <Search className="size-5 text-muted-foreground" />
              <input value={q} onChange={(e) => setQ(e.target.value)} className="h-full flex-1 bg-transparent text-sm outline-none placeholder:text-muted-foreground"
                     placeholder={t("Rechercher une facture, un contrat, un client…")} aria-label={t("Rechercher dans les documents")} />
            </label>
          </form>
        </div>

        {actions.length > 0 && (
          <div className="relative mt-6 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            {actions.map(({ to, icon: Icon, title, text, badge }) => (
              <Link key={to} to={to} className="group flex items-center gap-3 rounded-xl border border-white/10 bg-white/[0.06] p-3.5 transition hover:border-white/25 hover:bg-white/[0.1]">
                <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-white/10 text-white"><Icon className="size-5" /></span>
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-2 text-sm font-semibold text-white">
                    {title}{!!badge && <span className="rounded-full bg-amber-400 px-1.5 text-[11px] font-bold text-amber-950">{badge}</span>}
                  </span>
                  <span className="line-clamp-2 block text-xs leading-snug text-sidebar-foreground/70">{text}</span>
                </span>
              </Link>
            ))}
          </div>
        )}
      </section>

      {/* ---------------------------------------------------------------- figures */}
      {isLoading || !data ? (
        <Skeleton className="h-28" />
      ) : (
        <Card className="grid divide-y overflow-hidden sm:grid-cols-2 sm:divide-y-0 xl:grid-cols-4 xl:divide-x [&>*:nth-child(2)]:sm:border-l [&>*:nth-child(3)]:sm:border-t [&>*:nth-child(4)]:sm:border-l [&>*:nth-child(4)]:sm:border-t xl:[&>*]:!border-t-0">
          <Stat icon={FileText} tone="bg-blue-500/10 text-blue-600" label={t("Documents")} value={data.documents_total.toLocaleString(lang())}
                sub={t("{n} publiés", { n: data.by_status.published })} to="/documents" />
          <Stat icon={ClipboardCheck} tone="bg-amber-500/10 text-amber-600" label={t("À valider")} value={data.pending_validation}
                sub={data.pending_validation ? t("Validation humaine requise") : t("Rien en attente")} to="/validation" />
          <Stat icon={HardDrive} tone="bg-violet-500/10 text-violet-600" label={t("Stockage utilisé")} value={formatBytes(data.storage_bytes)} meter={storagePct}
                sub={storagePct !== null ? t("{pct} % de {size}", { pct: storagePct.toFixed(1), size: formatBytes(data.storage_quota_bytes) }) : undefined} />
          <Stat icon={Users} tone="bg-emerald-500/10 text-emerald-600" label={t("Utilisateurs")} value={data.users} meter={usersPct}
                sub={data.users_quota ? t("sur {n} licences", { n: data.users_quota }) : undefined} />
        </Card>
      )}

      <CheckoutAlertsCard />
      <PendingForMe />
      <PinnedReports />

      {/* ---------------------------------------------------------------- activity */}
      <div className="grid gap-6 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader title={t("Dépôts sur 30 jours")} description={t("Nombre de documents déposés par jour")} />
          <div className="h-64 p-4">
            {data && (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={data.uploads_last_30_days} margin={{ left: -20, right: 8, top: 8 }}>
                  <defs>
                    <linearGradient id="up" x1="0" x2="0" y1="0" y2="1">
                      <stop offset="0%" stopColor="hsl(var(--primary))" stopOpacity={0.3} />
                      <stop offset="100%" stopColor="hsl(var(--primary))" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="hsl(var(--border))" vertical={false} />
                  <XAxis dataKey="date" tickFormatter={(d: string) => d.slice(8, 10) + "/" + d.slice(5, 7)}
                         tick={{ fontSize: 11, fill: "hsl(var(--muted-foreground))" }} tickLine={false} axisLine={false} minTickGap={24} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "hsl(var(--muted-foreground))" }} tickLine={false} axisLine={false} />
                  <Tooltip contentStyle={{ background: "hsl(var(--card))", border: "1px solid hsl(var(--border))", borderRadius: 8, fontSize: 12 }} />
                  <Area type="monotone" dataKey="uploads" name={t("Dépôts")} stroke="hsl(var(--primary))" strokeWidth={2} fill="url(#up)" />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </div>
        </Card>

        <Card>
          <CardHeader title={t("Répartition par type")} />
          <div className="p-4">
            {data && onlyUnclassified ? (
              <div className="flex flex-col items-center px-3 py-8 text-center">
                <span className="flex size-12 items-center justify-center rounded-2xl bg-primary/10 text-primary"><Shapes className="size-6" /></span>
                <p className="mt-3 text-sm font-medium">{t("Vos {n} documents ne sont pas encore classés", { n: data.by_type[0].count })}</p>
                <p className="mt-1 text-xs text-muted-foreground">{t("Créez vos types (facture, contrat…) : l'IA les reconnaîtra ensuite toute seule.")}</p>
                {can("document_type:create") && <Link to="/admin/document-types" className="mt-3 text-sm font-medium text-primary hover:underline">{t("Créer mes types de documents")}</Link>}
              </div>
            ) : data && data.by_type.length > 0 ? (
              <>
                <div className="h-44">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie data={data.by_type} dataKey="count" nameKey="name" innerRadius={48} outerRadius={72} paddingAngle={2}>
                        {data.by_type.map((row) => <Cell key={row.name} fill={row.color} />)}
                      </Pie>
                      <Tooltip contentStyle={{ background: "hsl(var(--card))", border: "1px solid hsl(var(--border))", borderRadius: 8, fontSize: 12 }} />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
                <ul className="mt-2 space-y-1.5 text-sm">
                  {data.by_type.map((row) => (
                    <li key={row.name} className="flex items-center gap-2">
                      <span className="size-2.5 rounded-full" style={{ background: row.color }} />
                      <span className="flex-1 truncate">{t(row.name)}</span>
                      <span className="tabular text-muted-foreground">{row.count}</span>
                    </li>
                  ))}
                </ul>
              </>
            ) : (
              <p className="py-12 text-center text-sm text-muted-foreground">{t("Aucun document pour l'instant.")}</p>
            )}
          </div>
        </Card>
      </div>

      <div className="grid gap-6 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader title={t("Derniers documents")} actions={<Link to="/documents" className="text-xs font-medium text-primary hover:underline">{t("Tout voir")}</Link>} />
          <ul className="divide-y">
            {recent.data?.items.map((d) => (
              <li key={d.id}>
                <Link to={`/documents/${d.id}`} className="flex items-center gap-3 px-5 py-3 transition-colors hover:bg-muted/50">
                  <FileBadge ext={d.extension} />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium">{d.title}</span>
                    <span className="block truncate text-xs text-muted-foreground">{d.original_file_name ?? d.file_name}</span>
                  </span>
                  <DocumentStatusBadge status={d.status} />
                  <span className="hidden w-28 text-right text-xs text-muted-foreground sm:block">{timeAgo(d.created_at)}</span>
                </Link>
              </li>
            ))}
            {recent.data?.items.length === 0 && (
              <li className="flex flex-col items-center px-5 py-10 text-center">
                <span className="flex size-12 items-center justify-center rounded-2xl bg-primary/10 text-primary"><Upload className="size-6" /></span>
                <p className="mt-3 text-sm font-medium">{t("Déposez votre premier document pour démarrer.")}</p>
                <Link to="/documents?upload=1" className="mt-2 text-sm font-medium text-primary hover:underline">{t("Déposer des documents")}</Link>
              </li>
            )}
          </ul>
        </Card>
        <Card>
          <CardHeader title={t("Santé des traitements")} />
          <div className="space-y-3 p-5 text-sm">
            {data && !data.failed_jobs && (
              <div className="flex items-center gap-2 rounded-lg bg-success/10 px-3 py-2 text-success"><CheckCircle2 className="size-4" /> {t("Tous les traitements fonctionnent")}</div>
            )}
            <div className="flex items-center gap-3">
              <span className="flex size-8 items-center justify-center rounded-lg bg-muted"><Timer className="size-4 text-muted-foreground" /></span>
              <span className="flex-1">{t("Temps moyen d'OCR")}</span>
              <span className="tabular font-medium">{data?.ocr_avg_ms ? `${(data.ocr_avg_ms / 1000).toFixed(1)} s` : "—"}</span>
            </div>
            <div className="flex items-center gap-3">
              <span className={cn("flex size-8 items-center justify-center rounded-lg", data?.failed_jobs ? "bg-destructive/10" : "bg-muted")}>
                <AlertTriangle className={cn("size-4", data?.failed_jobs ? "text-destructive" : "text-muted-foreground")} /></span>
              <span className="flex-1">{t("Étapes en échec")}</span>
              <Link to="/processing?status=failed" className={cn("tabular font-medium hover:underline", data?.failed_jobs ? "text-destructive" : "")}>{data?.failed_jobs ?? 0}</Link>
            </div>
            <div className="flex items-center gap-3">
              <span className="flex size-8 items-center justify-center rounded-lg bg-muted"><FileText className="size-4 text-muted-foreground" /></span>
              <span className="flex-1">{t("En traitement")}</span>
              <span className="tabular font-medium">{data?.by_status.processing ?? 0}</span>
            </div>
          </div>
        </Card>
      </div>
    </div>
  );
}
