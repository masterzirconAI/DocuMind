import { LaunchVictor } from "@/features/victor/LaunchVictor";
import { PendingForMe, PinnedReports } from "@/features/home/PendingForMe";
import { CheckoutAlertsCard } from "@/features/documents/Checkout";
import { FileBadge, lang } from "@/features/home/stats";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Area, AreaChart, ResponsiveContainer, Tooltip, XAxis } from "recharts";
import {
  ClipboardCheck, FolderKanban, Loader2, MessageSquareText, PenLine, Search, SlidersHorizontal, Sparkles, Upload,
} from "lucide-react";
import { useDashboard, useDocuments } from "@/hooks/queries";
import { useFeatures } from "@/hooks/features";
import { useCan, useSessionStore } from "@/stores/session";
import { Card, CardHeader, Skeleton } from "@/components/ui/primitives";
import { DocumentStatusBadge } from "@/components/StatusBadge";
import { cn, timeAgo } from "@/utils/format";
import { t } from "@/i18n";

function greeting(name: string) {
  const h = new Date().getHours();
  if (h >= 18 || h < 5) return t("Bonsoir {name}", { name });
  return t("Bonjour {name}", { name });
}

/** One figure of the work strip: what is waiting, at a glance, and where to act on it. */
function Pulse({ label, value, to, tone, active }: { label: string; value: number | string; to: string; tone: string; active?: boolean }) {
  return (
    <Link to={to} className={cn("group flex min-w-0 flex-col gap-0.5 rounded-xl px-3 py-3 sm:px-4 transition hover:bg-muted/70", active && "bg-muted/50")}>
      <span className="flex items-center gap-2 truncate text-xs font-medium text-muted-foreground">
        <span className={cn("size-2 shrink-0 rounded-full", tone)} /> {label}
      </span>
      <span className="tabular text-2xl font-semibold tracking-tight">{value}</span>
    </Link>
  );
}

/**
 * Home of the processing centre. It only shows what the person works on — what waits for them,
 * what they deposited, how to find a document. Organisation figures (storage, licences, technical
 * health) live in the configuration space.
 */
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
  const firstName = user?.full_name.split(" ")[0] ?? "";
  const month = data?.uploads_last_30_days.reduce((a, d) => a + d.uploads, 0) ?? 0;

  const summary = (() => {
    if (!data) return "";
    const parts: string[] = [];
    if (data.pending_validation) parts.push(t("{n} document(s) attendent une validation", { n: data.pending_validation }));
    if (data.by_status.processing) parts.push(t("{n} en cours d'analyse", { n: data.by_status.processing }));
    return parts.length ? `${parts.join(", ")}.` : t("Tout est à jour : rien ne vous attend pour l'instant.");
  })();

  const actions = [
    { to: "/documents?upload=1", icon: Upload, title: t("Déposer"), text: t("PDF, scans, Office : l'analyse est automatique"), show: can("document:create"), primary: true },
    { to: "/validation", icon: ClipboardCheck, title: t("Valider"), text: t("Vérifier ce que l'IA a proposé"), badge: data?.pending_validation, show: can("metadata:validate") },
    { to: "/lina", icon: MessageSquareText, title: t("Demander à Lina"), text: t("Posez une question à vos documents"), show: hasModule("ai") && can("ai_assistant:read") },
    { to: "/write", icon: PenLine, title: t("Rédiger"), text: t("Un courrier, une note, un contrat avec Victor"), show: hasModule("victor") && can("document:create") },
    { to: "/projects", icon: FolderKanban, title: t("Projets"), text: t("Suivre l'avancement et les risques"), show: hasModule("projects") && can("project:read") },
  ].filter((a) => a.show !== false).slice(0, 4);

  return (
    <div className="space-y-6" data-testid="work-home">
      {/* ------------------------------------------------------------ welcome + search */}
      <section className="relative overflow-hidden rounded-3xl border border-slate-200/80 bg-white px-6 pb-5 pt-7 shadow-[0_1px_0_rgba(15,23,42,0.04),0_12px_32px_-18px_rgba(30,64,175,0.25)] dark:border-white/10 dark:bg-slate-900 sm:px-8"
               data-testid="welcome">
        <div className="pointer-events-none absolute inset-x-0 top-0 h-1 gradient-brand" aria-hidden="true" />
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <p className="text-[13px] text-muted-foreground first-letter:uppercase">
              {new Date().toLocaleDateString(lang(), { weekday: "long", day: "numeric", month: "long" })}{tenant ? `, ${tenant.name}` : ""}
            </p>
            <h1 className="mt-1 text-[28px] font-semibold leading-tight tracking-tight">{greeting(firstName)}</h1>
            <p className="mt-1.5 max-w-xl text-[15px] text-muted-foreground">{isLoading ? "…" : summary}</p>
          </div>
          {can("ai_assistant:read") && hasModule("victor") && (
            <LaunchVictor label={t("Demander à Victor")}
                          context={{ module: t("Accueil"), suggestions: ["Qu'est-ce qui m'attend aujourd'hui ?", "Résume l'activité documentaire de la semaine", "Quels documents sont en attente de traitement ?", "Fais un rapport des documents par type ce mois-ci"] }} />
          )}
        </div>

        <form className="mt-6" role="search"
              onSubmit={(e) => { e.preventDefault(); if (q.trim()) navigate(`/documents?q=${encodeURIComponent(q.trim())}&sort=relevance`); }}>
          <label className="flex h-14 items-center gap-3 rounded-2xl border border-slate-200 bg-slate-50 px-5 transition focus-within:border-primary/50 focus-within:bg-white focus-within:ring-4 focus-within:ring-primary/10 dark:border-white/10 dark:bg-white/5">
            <Search className="size-5 text-muted-foreground" />
            <input value={q} onChange={(e) => setQ(e.target.value)} className="h-full flex-1 bg-transparent text-[15px] outline-none placeholder:text-muted-foreground"
                   placeholder={t("Rechercher une facture, un contrat, un client…")} aria-label={t("Rechercher dans les documents")} />
            <span className="hidden items-center gap-1 text-xs text-muted-foreground sm:flex"><Sparkles className="size-3.5" /> {t("Recherche intelligente")}</span>
          </label>
        </form>

        {data ? (
          <div className="-mx-2 mt-4 grid grid-cols-2 gap-1 border-t pt-3 lg:grid-cols-4">
            <Pulse label={t("À valider")} value={data.pending_validation} to="/validation" tone="bg-amber-500" active={data.pending_validation > 0} />
            <Pulse label={t("En cours d'analyse")} value={data.by_status.processing ?? 0} to="/documents?status=processing" tone="bg-sky-500" />
            <Pulse label={t("Déposés sur 30 jours")} value={month.toLocaleString(lang())} to="/documents" tone="bg-violet-500" />
            <Pulse label={t("Documents")} value={data.documents_total.toLocaleString(lang())} to="/documents" tone="bg-emerald-500" />
          </div>
        ) : <Skeleton className="mt-4 h-16" />}
      </section>

      {/* ------------------------------------------------------------ quick actions */}
      {actions.length > 0 && (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {actions.map(({ to, icon: Icon, title, text, badge, primary }) => (
            <Link key={to} to={to}
                  className={cn("group flex items-center gap-3 rounded-2xl border p-4 transition",
                                primary ? "border-transparent gradient-brand text-white shadow-md shadow-blue-600/20 hover:brightness-110"
                                        : "border-slate-200 bg-white hover:border-primary/40 hover:shadow-sm dark:border-white/10 dark:bg-slate-900")}>
              <span className={cn("flex size-10 shrink-0 items-center justify-center rounded-xl", primary ? "bg-white/20" : "bg-primary/10 text-primary")}><Icon className="size-5" /></span>
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-2 text-sm font-semibold">
                  {title}{!!badge && <span className="rounded-full bg-amber-400 px-1.5 text-[11px] font-bold text-amber-950">{badge}</span>}
                </span>
                <span className={cn("line-clamp-2 block text-xs leading-snug", primary ? "text-white/80" : "text-muted-foreground")}>{text}</span>
              </span>
            </Link>
          ))}
        </div>
      )}

      <PendingForMe />
      <CheckoutAlertsCard />

      {/* ------------------------------------------------------------ my recent work */}
      <div className="grid gap-6 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader title={t("Derniers documents")} actions={<Link to="/documents" className="text-xs font-medium text-primary hover:underline">{t("Tout voir")}</Link>} />
          <ul className="divide-y">
            {recent.isLoading && <li className="flex justify-center py-10"><Loader2 className="size-5 animate-spin text-muted-foreground" /></li>}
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
                {can("document:create") && <Link to="/documents?upload=1" className="mt-2 text-sm font-medium text-primary hover:underline">{t("Déposer des documents")}</Link>}
              </li>
            )}
          </ul>
        </Card>
        <Card>
          <CardHeader title={t("Dépôts sur 30 jours")} description={t("{n} documents déposés", { n: month })} />
          <div className="h-48 px-2 pb-3">
            {data && (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={data.uploads_last_30_days} margin={{ left: 8, right: 8, top: 8 }}>
                  <defs>
                    <linearGradient id="up" x1="0" x2="0" y1="0" y2="1">
                      <stop offset="0%" stopColor="hsl(var(--primary))" stopOpacity={0.25} />
                      <stop offset="100%" stopColor="hsl(var(--primary))" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <XAxis dataKey="date" tickFormatter={(d: string) => d.slice(8, 10) + "/" + d.slice(5, 7)}
                         tick={{ fontSize: 11, fill: "hsl(var(--muted-foreground))" }} tickLine={false} axisLine={false} minTickGap={32} />
                  <Tooltip contentStyle={{ background: "hsl(var(--card))", border: "1px solid hsl(var(--border))", borderRadius: 8, fontSize: 12 }} />
                  <Area type="monotone" dataKey="uploads" name={t("Dépôts")} stroke="hsl(var(--primary))" strokeWidth={2} fill="url(#up)" />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </div>
        </Card>
      </div>

      <PinnedReports />

      {can("tenant_settings:administer") && (
        <Link to="/admin" className="flex items-center gap-3 rounded-2xl border border-dashed border-amber-400/60 bg-amber-50/60 px-5 py-3.5 text-sm transition hover:bg-amber-50 dark:bg-amber-500/5"
              data-testid="home-config-link">
          <SlidersHorizontal className="size-4 text-amber-600" />
          <span className="flex-1"><span className="font-medium">{t("Vous administrez cette organisation.")}</span>{" "}
            <span className="text-muted-foreground">{t("Stockage, licences, utilisateurs et santé des traitements sont dans l'espace Configuration.")}</span></span>
          <span className="text-xs font-semibold text-amber-700 dark:text-amber-400">{t("Ouvrir la configuration")}</span>
        </Link>
      )}
    </div>
  );
}
