import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Hammer as BuilderIcon,
  MessagesSquare,
  KeySquare,
  Megaphone,
  Radar,
  PanelsTopLeft,
  Wand2,
  Route,
  SlidersHorizontal,
  ScanText,
  Mail,
  HardDrive,
  AtSign,
  FolderKanban,
  Menu,
  X,
  Blocks,
  Bot,
  Boxes,
  BrainCircuit,
  Building2,
  ChevronsUpDown,
  ClipboardCheck,
  Cpu,
  FolderTree,
  GitBranch,
  ListChecks,
  Share2,
  Activity,
  Archive,
  FolderArchive,
  BadgeEuro,
  BarChart3,
  LifeBuoy,
  MessageCircleQuestion, FileSignature,
  Plug,
  ShieldCheck,
  Sparkles,
  Zap,
  LayoutDashboard,
  LogOut,
  Monitor,
  Moon,
  ScrollText,
  Settings,
  Shapes,
  Sun,
  Trash2,
  Users,
  Waypoints,
  Eye,
  Server,
  LayoutTemplate,
  PenLine,
  Upload,
  FolderHeart,
  FolderSearch,
  Crown,
} from "lucide-react";
import { toast } from "sonner";
import { exitSupervision } from "@/lib/supervision";
import { TrialBanner } from "@/features/demo/TrialBanner";
import { BetaBanner } from "@/features/beta/BetaBanner";
import { VictorDock } from "@/features/victor/VictorDock";
import { AnnouncementPopup } from "@/features/announcements/AnnouncementPopup";
import { GuideTour } from "@/features/onboarding/GuideTour";
import { Wazer } from "@/features/wazer/Wazer";
import { api } from "@/api/client";
import { useCan, useSessionStore, useUiStore } from "@/stores/session";
import type { Session } from "@/types/api";
import { cn, initials } from "@/utils/format";
import {
  DropdownContent,
  DropdownItem,
  DropdownLabel,
  DropdownMenu,
  DropdownSeparator,
  DropdownTrigger,
} from "@/components/ui/overlay";
import { GlobalSearch } from "@/features/GlobalSearch";
import { Logo } from "@/components/Logo";
import { Button } from "@/components/ui/primitives";
import { NotificationBell } from "@/features/NotificationBell";
import { ServiceSwitcher } from "@/features/ServiceSwitcher";
import { LanguageSwitch } from "@/features/LanguageSwitch";
import { SupportButton } from "@/features/support/SupportButton";
import { ForcePasswordDialog } from "@/features/ForcePasswordDialog";
import { useFeatures } from "@/hooks/features";
import { t } from "@/i18n";

type NavItem = { to: string; label: string; icon: typeof LayoutDashboard; perm?: string; soon?: boolean; module?: string; flag?: "risks"; membersOnly?: boolean };

/** Three separate spaces: the processing centre (everyone, administrators included), the organisation's
 *  configuration (administrators) and the Pilot (platform team). */
type Mode = "work" | "config" | "pilot";
const NAV: { section: string; mode: Mode; items: NavItem[] }[] = [
  {
    section: t("Mon travail"), mode: "work",
    items: [
      { to: "/", label: t("Accueil"), icon: LayoutDashboard },
      { to: "/my-space", label: t("Mon espace"), icon: FolderHeart, perm: "document:read" },
      { to: "/workspace", label: t("Poste de traitement"), icon: PanelsTopLeft, perm: "document:read" },
      { to: "/tasks", label: t("Mes tâches"), icon: ListChecks, perm: "workflow:read", module: "workflows" },
      { to: "/validation", label: t("Validation"), icon: ClipboardCheck, perm: "metadata:validate" },
    ],
  },
  {
    section: t("Documents"), mode: "work",
    items: [
      { to: "/explorer", label: t("Explorateur"), icon: FolderSearch, perm: "document:read" },
      { to: "/documents", label: t("Recherche avancée"), icon: FolderTree, perm: "document:read" },
      { to: "/binders", label: t("Classeurs"), icon: FolderArchive, perm: "document:read" },
      { to: "/objects", label: t("Référentiels"), icon: Boxes, perm: "business_object:read" },
      { to: "/signatures", label: t("Signatures"), icon: FileSignature, perm: "document:read", module: "signature" },
      { to: "/shares", label: t("Partages externes"), icon: Share2, perm: "document:share", module: "sharing" },
      { to: "/trash", label: t("Corbeille"), icon: Trash2, perm: "document:delete" },
    ],
  },
  {
    section: t("Échanges"), mode: "work",
    items: [
      { to: "/requests", label: t("Demandes d'info"), icon: MessageCircleQuestion, perm: "document:read" },
      { to: "/discussions", label: t("Discussions"), icon: MessagesSquare, perm: "document:read" },
      { to: "/announcements", label: t("Annonces"), icon: Megaphone },
    ],
  },
  {
    section: t("Intelligence"), mode: "work",
    items: [
      { to: "/victor", label: t("Victor"), icon: Sparkles, perm: "ai_assistant:read", module: "victor" },
      { to: "/write", label: t("Rédiger avec Victor"), icon: PenLine, perm: "document:create", module: "victor" },
      { to: "/lina", label: t("Assistant Lina"), icon: Bot, perm: "ai_assistant:read", module: "ai" },
      { to: "/agents", label: t("Agents IA"), icon: Bot, perm: "ai_assistant:read", module: "agents" },
      { to: "/projects", label: t("Projets"), icon: FolderKanban, perm: "project:read", module: "projects" },
      { to: "/reports", label: t("Reporting"), icon: BarChart3, perm: "report:read", module: "reporting" },
      { to: "/risks", label: t("Risques"), icon: Radar, perm: "risk:read", flag: "risks" },
    ],
  },
  {
    section: t("Aide"), mode: "work",
    items: [
      { to: "/support", label: t("Support"), icon: LifeBuoy, module: "support" },
      { to: "/licences", label: t("Licences"), icon: BadgeEuro, membersOnly: true },
    ],
  },
  {
    section: t("Organisation"), mode: "config",
    items: [
      { to: "/admin", label: t("Vue d'ensemble"), icon: LayoutDashboard, perm: "tenant_settings:administer" },
    ],
  },
  {
    section: t("Modèle documentaire"), mode: "config",
    items: [
      { to: "/admin/builder", label: t("Smart Builder"), icon: BuilderIcon, perm: "tenant_settings:administer" },
      { to: "/admin/document-types", label: t("Types documentaires"), icon: Shapes, perm: "document_type:create" },
      { to: "/admin/object-types", label: t("Types d'objets"), icon: Blocks, perm: "object_type:update" },
      { to: "/admin/workflows", label: t("Workflows"), icon: GitBranch, perm: "workflow:create", module: "workflows" },
      { to: "/admin/auto-processing", label: t("Traitement automatique"), icon: Wand2, perm: "tenant_settings:administer" },
      { to: "/admin/automation", label: t("Événements & règles"), icon: Zap, perm: "tenant_settings:administer" },
      { to: "/admin/retention", label: t("Conservation"), icon: Archive, perm: "tenant_settings:administer" },
      { to: "/admin/document-policies", label: t("Modèles, échéances & protection"), icon: LayoutTemplate, perm: "tenant_settings:administer" },
      { to: "/admin/risks", label: t("Gestion des risques"), icon: Radar, perm: "risk:administer" },
    ],
  },
  {
    section: t("Accès & organisation"), mode: "config",
    items: [
      { to: "/admin/users", label: t("Utilisateurs & rôles"), icon: Users, perm: "user:read" },
      { to: "/admin/groups", label: t("Groupes de sécurité"), icon: ShieldCheck, perm: "group:read" },
      { to: "/admin/services", label: t("Services"), icon: Building2, perm: "service:read" },
    ],
  },
  {
    section: t("Connexions & intelligence"), mode: "config",
    items: [
      { to: "/admin/integrations", label: t("Intégrations"), icon: Plug, perm: "connector:read" },
      { to: "/admin/ai", label: t("Intelligence IA"), icon: BrainCircuit, perm: "prompt:read" },
      { to: "/admin/storage", label: t("Stockage des fichiers"), icon: HardDrive, perm: "tenant_settings:administer" },
      { to: "/admin/branding", label: t("E-mails & logo"), icon: Mail, perm: "tenant_settings:administer" },
    ],
  },
  {
    section: t("Abonnement"), mode: "config",
    items: [
      { to: "/licences", label: t("Licences & panier"), icon: BadgeEuro, perm: "tenant_settings:administer" },
    ],
  },
  {
    section: t("Contrôle"), mode: "config",
    items: [
      { to: "/processing", label: t("Traitements techniques"), icon: Cpu, perm: "processing:read" },
      { to: "/admin/audit", label: t("Journal d'audit"), icon: ScrollText, perm: "audit:read" },
      { to: "/admin/logs", label: t("Événements & logs"), icon: Activity, perm: "audit:read" },
    ],
  },
];
const ADMIN_PERMS = ["tenant_settings:administer", "user:read", "document_type:create", "object_type:update", "workflow:create",
                     "risk:administer", "connector:read", "prompt:read", "audit:read"];

const CONFIG_PATHS = NAV.filter((g) => g.mode === "config").flatMap((g) => g.items.map((i) => i.to)).filter((p) => p !== "/licences");

const PILOT_NAV: { section: string; items: (NavItem & { admin?: boolean })[] }[] = [
  { section: t("Clients"), items: [
    { to: "/platform", label: t("Tenants & plans"), icon: Waypoints },
    { to: "/platform/tenant-admin", label: t("Gestion des tenants"), icon: Eye, admin: true },
    { to: "/platform/commerce", label: t("Licences & facturation"), icon: BadgeEuro },
    { to: "/platform/support", label: t("Support"), icon: LifeBuoy },
  ] },
  { section: t("Plateforme"), items: [
    { to: "/platform/openrouter", label: t("Fournisseurs d'IA"), icon: Route },
    { to: "/platform/infrastructure", label: t("Infrastructure & stockage"), icon: Server, admin: true },
    { to: "/platform/rag", label: t("Moteur RAG"), icon: BrainCircuit },
    { to: "/platform/ocr", label: t("OCR des documents"), icon: ScanText },
    { to: "/platform/builder", label: t("Smart Builder"), icon: BuilderIcon, admin: true },
  ] },
  { section: t("Accès & messages"), items: [
    { to: "/platform/sso", label: t("SSO Google & Microsoft"), icon: KeySquare },
    { to: "/platform/email", label: t("Envoi des e-mails"), icon: AtSign },
    { to: "/platform/staff", label: t("Équipe plateforme"), icon: ShieldCheck },
    { to: "/platform/logs", label: t("Événements & logs"), icon: Activity },
  ] },
];

const SPACE: Record<Mode, { label: string; hint: string; icon: typeof LayoutDashboard }> = {
  work: { label: t("Centre de traitement"), hint: t("Vos documents et vos tâches"), icon: PanelsTopLeft },
  config: { label: t("Configuration"), hint: t("Réglages de l'organisation"), icon: SlidersHorizontal },
  pilot: { label: t("Pilote"), hint: t("Administration de la plateforme"), icon: Crown },
};

function NavEntry({ item, light = false }: { item: NavItem; light?: boolean }) {
  return (
    <NavLink
      to={item.to}
      end={item.to === "/" || item.to === "/platform" || item.to === "/admin" || item.to === "/admin/users"}
      className={({ isActive }) =>
        cn(
          "group relative flex items-center gap-3 rounded-lg px-3 py-2 text-[13px] font-medium transition-all",
          light
            ? isActive
              ? "bg-primary/10 font-semibold text-primary before:absolute before:left-0 before:top-1/2 before:h-5 before:w-[3px] before:-translate-y-1/2 before:rounded-r-full before:bg-primary"
              : "text-slate-600 hover:bg-slate-100 hover:text-slate-900 dark:text-slate-300 dark:hover:bg-white/5 dark:hover:text-white"
            : isActive && !item.soon
            ? "bg-gradient-to-r from-blue-500/25 via-indigo-500/15 to-transparent text-white shadow-[inset_0_0_0_1px_rgba(255,255,255,0.06)] before:absolute before:left-0 before:top-1/2 before:h-5 before:w-[3px] before:-translate-y-1/2 before:rounded-r-full before:bg-gradient-to-b before:from-sky-300 before:to-violet-400"
            : "text-sidebar-foreground/75 hover:bg-white/[0.06] hover:text-white",
        )
      }
    >
      <item.icon className="size-4 shrink-0 opacity-90 transition group-hover:scale-110" />
      <span className="truncate">{item.label}</span>
      {item.soon && (
        <span className="ml-auto rounded bg-white/10 px-1.5 py-0.5 text-[10px] text-sidebar-muted">
          {t("À venir")}
        </span>
      )}
    </NavLink>
  );
}

export function AppShell() {
  const [menuOpen, setMenuOpen] = useState(false);
  const routeLocation = useLocation();
  useEffect(() => { setMenuOpen(false); }, [routeLocation.pathname]);
  const session = useSessionStore((s) => s.session)!;
  const setSession = useSessionStore((s) => s.setSession);
  const { theme, setTheme } = useUiStore();
  const can = useCan();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const riskCfg = useQuery({ queryKey: ["risks", "config"], queryFn: () => api<{ enabled: boolean }>("/risks/config"),
                             enabled: !!session?.tenant, staleTime: 60_000 });
  const flags = { risks: !!riskCfg.data?.enabled };
  const location = routeLocation;
  const hasModule = useFeatures();
  const configItems = NAV.filter((g) => g.mode === "config").flatMap((g) => g.items).filter((i) => (!i.perm || can(i.perm)) && hasModule(i.module) && (!i.flag || flags[i.flag]));
  // Reading groups, services or the technical queue is part of normal work: the configuration space opens only
  // for people holding at least one administrative permission.
  const canConfigure = !!session?.tenant && configItems.length > 0 && ADMIN_PERMS.some((perm) => can(perm));
  const visible = (i: NavItem) => (!i.perm || can(i.perm)) && hasModule(i.module) && (!i.flag || flags[i.flag]) && !(i.membersOnly && canConfigure);
  const isPlatform = session.platform_capabilities.includes("platform:read");
  const pilotAdmin = session.platform_capabilities.includes("platform:administer");
  const routeMode: Mode | null = location.pathname.startsWith("/platform") ? "pilot"
    : CONFIG_PATHS.some((p) => location.pathname === p || location.pathname.startsWith(`${p}/`)) ? "config"
    : location.pathname === "/licences" && canConfigure ? "config" : null;
  const [modePref, setModePref] = useState<Mode>(() => { try { return (localStorage.getItem("doctasens-mode") as Mode) || "work"; } catch { return "work"; } });
  const allowed = (m: Mode) => m === "work" ? !!session.tenant : m === "config" ? canConfigure : isPlatform;
  const fallback: Mode = session.tenant ? "work" : "pilot";
  const mode: Mode = routeMode && allowed(routeMode) ? routeMode
    : location.pathname === "/settings" && allowed(modePref) ? modePref : fallback;
  const spaces = (["work", "config", "pilot"] as Mode[]).filter(allowed);
  const switchMode = (m: Mode) => {
    setModePref(m);
    try { localStorage.setItem("doctasens-mode", m); } catch { /* private mode */ }
    navigate(m === "config" ? configItems[0]?.to ?? "/" : m === "pilot" ? "/platform" : "/");
  };
  const light = mode === "work";

  const switchTenant = async (tenantId: string) => {
    try {
      const s = await api<Session>("/auth/switch-tenant", { method: "POST", body: { tenant_id: tenantId } });
      setSession(s);
      qc.clear();
      navigate("/");
      toast.success(`Organisation : ${s.tenant?.name}`);
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  const logout = async () => {
    try {
      await api("/auth/logout", { method: "POST" });
    } finally {
      setSession(null);
      qc.clear();
      navigate("/login");
    }
  };

  const sidebar = (
    <>
        <Link to={mode === "pilot" ? "/platform" : "/"} className="flex h-14 items-center gap-2.5 px-5">
          <Logo tone={light ? "dark" : "light"} />
        </Link>
        <div className={cn("mx-5 -mt-1 mb-3 flex items-center gap-1.5 text-[11px] font-medium", light ? "text-slate-500" : "text-sidebar-muted")}>
          {(() => { const I = SPACE[mode].icon; return <I className="size-3.5" />; })()} {SPACE[mode].label}
        </div>

        {session.tenant && (
          <DropdownMenu>
            <DropdownTrigger asChild>
              <button className={cn("mx-3 mb-3 flex items-center gap-2.5 rounded-lg border px-3 py-2 text-left",
                                    light ? "border-slate-200 bg-white hover:bg-slate-50 dark:border-white/10 dark:bg-white/5" : "border-white/10 bg-white/5 hover:bg-white/10")}>
                <div className={cn("flex size-7 items-center justify-center rounded-md text-xs font-semibold", light ? "bg-primary/10 text-primary" : "bg-blue-500/20 text-blue-200")}>
                  {initials(session.tenant.name)}
                </div>
                <div className="min-w-0 flex-1">
                  <div className={cn("truncate text-[13px] font-medium", light ? "text-slate-900 dark:text-white" : "text-white")}>{session.tenant.name}</div>
                  <div className={cn("truncate text-[11px]", light ? "text-slate-500" : "text-sidebar-muted")}>{session.tenant.slug}</div>
                </div>
                <ChevronsUpDown className={cn("size-3.5", light ? "text-slate-400" : "text-sidebar-muted")} />
              </button>
            </DropdownTrigger>
            <DropdownContent align="start">
              <DropdownLabel>{t("Organisations")}</DropdownLabel>
              {session.tenants.map((t) => (
                <DropdownItem key={t.id} onSelect={() => t.id !== session.tenant?.id && switchTenant(t.id)}>
                  <Building2 /> {t.name}
                  {t.id === session.tenant?.id && <span className="ml-auto text-xs text-primary">actif</span>}
                </DropdownItem>
              ))}
            </DropdownContent>
          </DropdownMenu>
        )}

        {spaces.length > 1 && (
          <div className={cn("mx-3 mb-3 grid gap-1 rounded-lg p-1 lg:hidden", light ? "bg-slate-100 dark:bg-white/5" : "bg-white/5")} style={{ gridTemplateColumns: `repeat(${spaces.length}, minmax(0, 1fr))` }}>
            {spaces.map((m) => (
              <button key={m} onClick={() => mode !== m && switchMode(m)}
                      className={cn("rounded-md py-1.5 text-[11px] font-semibold", mode === m ? (light ? "bg-white text-primary shadow-sm dark:bg-white/15 dark:text-white" : "bg-white/15 text-white") : light ? "text-slate-500" : "text-sidebar-muted")}>
                {m === "work" ? t("Traitement") : SPACE[m].label}
              </button>))}
          </div>
        )}
        {mode === "work" && session.tenant && can("document:create") && (
          <div className="mx-3 mb-4">
            <Button className="w-full justify-center shadow-sm" onClick={() => navigate("/documents?upload=1")}><Upload className="size-4" /> {t("Déposer des documents")}</Button>
          </div>
        )}
        {mode === "config" && <div className="mx-3 mb-3 rounded-lg border border-amber-400/30 bg-amber-400/10 px-3 py-2 text-[11px] leading-snug text-amber-100">{t("Mode configuration : les changements s'appliquent à toute l'organisation.")}</div>}
        {mode === "pilot" && <div className="mx-3 mb-3 rounded-lg border border-violet-400/30 bg-violet-400/10 px-3 py-2 text-[11px] leading-snug text-violet-100">{t("Espace Pilote : ces réglages concernent toute la plateforme et toutes les organisations.")}</div>}
        <nav className="scrollbar-thin flex-1 space-y-5 overflow-y-auto px-3 pb-4">
          {session.tenant && mode !== "pilot" &&
            NAV.filter((group) => group.mode === mode).map((group) => {
              const items = group.items.filter(visible);
              if (!items.length) return null;
              return (
                <div key={group.section}>
                  <div className={cn("mb-1.5 px-3 text-[11px] font-semibold uppercase tracking-wide", light ? "text-slate-400" : "text-sidebar-muted")}>
                    {group.section}
                  </div>
                  <div className="space-y-0.5">
                    {items.map((item) => <NavEntry key={item.to} item={item} light={light} />)}
                  </div>
                </div>
              );
            })}
          {mode === "pilot" && PILOT_NAV.map((group) => {
            const items = group.items.filter((i) => !i.admin || pilotAdmin);
            return (
              <div key={group.section}>
                <div className="mb-1.5 px-3 text-[11px] font-semibold uppercase tracking-wide text-sidebar-muted">{group.section}</div>
                <div className="space-y-0.5">{items.map((item) => <NavEntry key={item.to} item={item} />)}</div>
              </div>
            );
          })}
        </nav>
        <div className={cn("border-t px-3 py-3", light ? "border-slate-200 dark:border-white/10" : "border-white/10")}>
          <NavEntry item={{ to: "/settings", label: t("Paramètres"), icon: Settings }} light={light} />
        </div>
    </>
  );

  return (
    <div className="flex h-full">
      <aside data-space={mode} className={cn("relative hidden w-64 shrink-0 flex-col overflow-hidden md:flex",
                                             light ? "border-r border-slate-200 bg-white text-slate-700 dark:border-white/10 dark:bg-slate-950 dark:text-slate-200" : "bg-sidebar text-sidebar-foreground")}>
        {!light && <>
          <div className={cn("pointer-events-none absolute -left-24 -top-24 size-64 rounded-full blur-3xl", mode === "pilot" ? "bg-violet-500/25" : "bg-amber-500/15")} aria-hidden="true" />
          <div className="pointer-events-none absolute -bottom-32 -right-24 size-64 rounded-full bg-violet-500/15 blur-3xl" aria-hidden="true" />
        </>}
        <div className="relative flex min-h-0 flex-1 flex-col">{sidebar}</div>
      </aside>
      {menuOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden" role="dialog" aria-modal="true" aria-label={t("Menu")}>
          <button className="absolute inset-0 bg-black/50" aria-label={t("Fermer le menu")} onClick={() => setMenuOpen(false)} />
          <aside className={cn("relative flex w-72 max-w-[85%] flex-col shadow-2xl", light ? "bg-white text-slate-700 dark:bg-slate-950 dark:text-slate-200" : "bg-sidebar text-sidebar-foreground")} data-testid="mobile-nav">
            <button className="absolute right-2 top-3 rounded-md p-2 text-sidebar-muted hover:text-white" aria-label={t("Fermer le menu")} onClick={() => setMenuOpen(false)}>
              <X className="size-4" />
            </button>
            {sidebar}
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <BetaBanner />
        {session.supervision && <SupervisionBanner name={session.supervision.tenant_name} expiresAt={session.supervision.expires_at} />}
        {!session.supervision && session.tenant?.trial_ends_at && <TrialBanner endsAt={session.tenant.trial_ends_at} />}
        <header className="relative z-10 flex h-14 shrink-0 items-center gap-2 border-b border-border/70 bg-card/80 px-2 backdrop-blur-md sm:gap-4 sm:px-4 md:px-6">
          <button className="rounded-md p-2 text-muted-foreground hover:bg-muted md:hidden" aria-label={t("Ouvrir le menu")}
                  data-testid="mobile-menu" onClick={() => setMenuOpen(true)}>
            <Menu className="size-5" />
          </button>
          {spaces.length > 1 && (
            <div role="tablist" aria-label={t("Espace")} className="hidden shrink-0 items-center rounded-xl border border-border/80 bg-muted/60 p-0.5 lg:flex">
              {spaces.map((m) => {
                const Icon = SPACE[m].icon;
                return (
                  <button key={m} role="tab" aria-selected={mode === m} onClick={() => mode !== m && switchMode(m)} data-testid={`mode-${m}`} title={SPACE[m].hint}
                          className={cn("inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition",
                                        mode === m ? (m === "config" ? "bg-amber-500 text-white shadow-sm" : m === "pilot" ? "bg-violet-600 text-white shadow-sm" : "gradient-brand text-white shadow-sm") : "text-muted-foreground hover:text-foreground")}>
                    <Icon className="size-3.5" /> {m === "work" ? t("Traitement") : SPACE[m].label}
                  </button>);
              })}
            </div>
          )}
          {session.tenant ? <div className="min-w-0 flex-1"><GlobalSearch /></div> : <div className="flex-1" />}
          <div className="ml-auto flex shrink-0 items-center gap-0.5 sm:gap-1">
            {session.tenant && <ServiceSwitcher />}
            <LanguageSwitch className="hidden sm:flex" />
            {session.tenant && hasModule("support") && <span className="hidden sm:contents"><SupportButton /></span>}
            {session.tenant && <NotificationBell />}
            <button
              className="hidden rounded-md p-2 text-muted-foreground hover:bg-muted sm:inline-flex"
              aria-label={t("Changer de thème")}
              onClick={() => setTheme(theme === "light" ? "dark" : theme === "dark" ? "system" : "light")}
              title={`Thème : ${theme}`}
            >
              {theme === "light" ? <Sun className="size-4" /> : theme === "dark" ? <Moon className="size-4" /> : <Monitor className="size-4" />}
            </button>
            <DropdownMenu>
              <DropdownTrigger asChild>
                <button className="flex items-center gap-2 rounded-md py-1 pl-1 pr-2 hover:bg-muted" aria-label={t("Menu utilisateur")}>
                  <div className="flex size-8 items-center justify-center rounded-full bg-primary text-xs font-semibold text-primary-foreground">
                    {initials(session.user.full_name)}
                  </div>
                  <div className="hidden text-left sm:block">
                    <div className="text-[13px] font-medium leading-tight">{session.user.full_name}</div>
                    <div className="text-[11px] leading-tight text-muted-foreground">{session.user.email}</div>
                  </div>
                </button>
              </DropdownTrigger>
              <DropdownContent>
                <DropdownItem onSelect={() => navigate("/settings")}>
                  <Settings /> {t("Paramètres du compte")}
                </DropdownItem>
                <DropdownSeparator />
                {session.supervision ? (
                  <DropdownItem onSelect={() => void exitSupervision()}>
                    <Eye /> {t("Quitter la vue administrateur")}
                  </DropdownItem>
                ) : (
                  <DropdownItem onSelect={logout} destructive>
                    <LogOut /> {t("Se déconnecter")}
                  </DropdownItem>
                )}
              </DropdownContent>
            </DropdownMenu>
          </div>
        </header>
        {routeLocation.pathname === "/workspace" ? (
          <main className="app-main flex min-h-0 flex-1 overflow-hidden"><Outlet /></main>
        ) : (
        <main className={cn("app-main flex-1 overflow-y-auto", light && "bg-gradient-to-b from-slate-50 to-white dark:from-slate-950 dark:to-slate-950")}>
          <div className="mx-auto w-full max-w-[1400px] px-4 py-7 md:px-8">
            <Outlet />
          </div>
        </main>
        )}
        {session.tenant && !session.supervision && can("ai_assistant:read") && hasModule("victor") && <VictorDock />}
        {session.tenant && !session.supervision && <AnnouncementPopup />}
        <GuideTour />
        <Wazer />
        {session.user.must_change_password && <ForcePasswordDialog />}
      </div>
    </div>
  );
}


function SupervisionBanner({ name, expiresAt }: { name: string; expiresAt: string }) {
  const [left, setLeft] = useState(() => Math.max(0, Math.round((new Date(expiresAt).getTime() - Date.now()) / 60000)));
  useEffect(() => {
    const id = window.setInterval(() => {
      const m = Math.max(0, Math.round((new Date(expiresAt).getTime() - Date.now()) / 60000));
      setLeft(m);
      if (m <= 0) void exitSupervision("expired");
    }, 30000);
    return () => window.clearInterval(id);
  }, [expiresAt]);
  return (
    <div className="flex flex-wrap items-center gap-2 bg-amber-500 px-4 py-1.5 text-[13px] font-medium text-amber-950" role="status" data-testid="supervision-banner">
      <Eye className="size-4" />
      <span className="flex-1">{t("Vue administrateur de")} « {name} » · {t("lecture seule")} · {left} min</span>
      <button className="rounded bg-amber-950/10 px-2 py-0.5 hover:bg-amber-950/20" onClick={() => void exitSupervision()}>{t("Quitter")}</button>
    </div>
  );
}
