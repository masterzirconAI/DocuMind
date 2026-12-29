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
import { NotificationBell } from "@/features/NotificationBell";
import { ServiceSwitcher } from "@/features/ServiceSwitcher";
import { LanguageSwitch } from "@/features/LanguageSwitch";
import { SupportButton } from "@/features/support/SupportButton";
import { ForcePasswordDialog } from "@/features/ForcePasswordDialog";
import { useFeatures } from "@/hooks/features";
import { t } from "@/i18n";

type NavItem = { to: string; label: string; icon: typeof LayoutDashboard; perm?: string; soon?: boolean; module?: string; flag?: "risks" };

type Mode = "work" | "config";
const NAV: { section: string; mode: Mode; items: NavItem[] }[] = [
  {
    section: t("Traitement"), mode: "work",
    items: [
      { to: "/workspace", label: t("Poste de traitement"), icon: PanelsTopLeft, perm: "document:read" },
      { to: "/", label: t("Tableau de bord"), icon: LayoutDashboard },
      { to: "/tasks", label: t("Mes tâches"), icon: ListChecks, perm: "workflow:read", module: "workflows" },
      { to: "/documents", label: t("Documents"), icon: FolderTree, perm: "document:read" },
      { to: "/validation", label: t("Validation"), icon: ClipboardCheck, perm: "metadata:validate" },
      { to: "/binders", label: t("Classeurs"), icon: FolderArchive, perm: "document:read" },
      { to: "/objects", label: t("Référentiels"), icon: Boxes, perm: "business_object:read" },
      { to: "/requests", label: t("Demandes d'info"), icon: MessageCircleQuestion, perm: "document:read" },
      { to: "/discussions", label: t("Discussions"), icon: MessagesSquare, perm: "document:read" },
      { to: "/signatures", label: t("Signatures"), icon: FileSignature, perm: "document:read", module: "signature" },
      { to: "/shares", label: t("Partages externes"), icon: Share2, perm: "document:share", module: "sharing" },
      { to: "/announcements", label: t("Annonces"), icon: Megaphone },
      { to: "/trash", label: t("Corbeille"), icon: Trash2, perm: "document:delete" },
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
      { to: "/licences", label: t("Licences"), icon: BadgeEuro },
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
    section: t("Contrôle"), mode: "config",
    items: [
      { to: "/processing", label: t("Traitements techniques"), icon: Cpu, perm: "processing:read" },
      { to: "/admin/audit", label: t("Journal d'audit"), icon: ScrollText, perm: "audit:read" },
      { to: "/admin/logs", label: t("Événements & logs"), icon: Activity, perm: "audit:read" },
    ],
  },
];
const CONFIG_PATHS = NAV.filter((g) => g.mode === "config").flatMap((g) => g.items.map((i) => i.to));

function NavEntry({ item }: { item: NavItem }) {
  return (
    <NavLink
      to={item.to}
      end={item.to === "/" || item.to === "/platform" || item.to === "/admin/users"}
      className={({ isActive }) =>
        cn(
          "group relative flex items-center gap-3 rounded-lg px-3 py-2 text-[13px] font-medium transition-all",
          isActive && !item.soon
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
  const visible = (i: NavItem) => (!i.perm || can(i.perm)) && hasModule(i.module) && (!i.flag || flags[i.flag]);
  const configItems = NAV.filter((g) => g.mode === "config").flatMap((g) => g.items).filter(visible);
  const canConfigure = !!session?.tenant && configItems.length > 0;
  const routeMode: Mode | null = CONFIG_PATHS.some((p) => location.pathname === p || location.pathname.startsWith(`${p}/`)) ? "config" : null;
  const [modePref, setModePref] = useState<Mode>(() => { try { return (localStorage.getItem("doctasens-mode") as Mode) || "work"; } catch { return "work"; } });
  const mode: Mode = canConfigure ? (routeMode ?? (location.pathname === "/settings" ? modePref : "work")) : "work";
  const switchMode = (m: Mode) => {
    setModePref(m);
    try { localStorage.setItem("doctasens-mode", m); } catch { /* private mode */ }
    navigate(m === "config" ? configItems[0]?.to ?? "/" : "/workspace");
  };
  const isPlatform = session.platform_capabilities.includes("platform:read");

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
        <Link to="/" className="flex h-14 items-center gap-2.5 px-5">
          <Logo />
        </Link>

        {session.tenant && (
          <DropdownMenu>
            <DropdownTrigger asChild>
              <button className="mx-3 mb-3 flex items-center gap-2.5 rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-left hover:bg-white/10">
                <div className="flex size-7 items-center justify-center rounded-md bg-blue-500/20 text-xs font-semibold text-blue-200">
                  {initials(session.tenant.name)}
                </div>
                <div className="min-w-0 flex-1">
                  <div className="truncate text-[13px] font-medium text-white">{session.tenant.name}</div>
                  <div className="truncate text-[11px] text-sidebar-muted">{session.tenant.slug}</div>
                </div>
                <ChevronsUpDown className="size-3.5 text-sidebar-muted" />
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

        {canConfigure && (
          <div className="mx-3 mb-3 grid grid-cols-2 gap-1 rounded-lg bg-white/5 p-1 lg:hidden">
            {([["work", t("Traitement")], ["config", t("Configuration")]] as const).map(([m, label]) => (
              <button key={m} onClick={() => mode !== m && switchMode(m)} className={cn("rounded-md py-1.5 text-[11px] font-semibold", mode === m ? "bg-white/15 text-white" : "text-sidebar-muted")}>{label}</button>))}
          </div>
        )}
        {mode === "config" && <div className="mx-3 mb-3 rounded-lg border border-amber-400/30 bg-amber-400/10 px-3 py-2 text-[11px] leading-snug text-amber-100">{t("Mode configuration : les changements s'appliquent à toute l'organisation.")}</div>}
        <nav className="scrollbar-thin flex-1 space-y-5 overflow-y-auto px-3 pb-4">
          {session.tenant &&
            NAV.filter((group) => group.mode === mode || !canConfigure).map((group) => {
              const items = group.items.filter(visible);
              if (!items.length) return null;
              return (
                <div key={group.section}>
                  <div className="mb-1.5 px-3 text-xs font-medium text-sidebar-muted">
                    {group.section}
                  </div>
                  <div className="space-y-0.5">
                    {items.map((item) => (
                      <NavEntry key={item.to} item={item} />
                    ))}
                  </div>
                </div>
              );
            })}
          {isPlatform && (
            <div>
              <div className="mb-1.5 px-3 text-xs font-medium text-sidebar-muted">
                {t("Pilot · Plateforme")}
              </div>
              <NavEntry item={{ to: "/platform", label: t("Tenants & plans"), icon: Waypoints }} />
              {session.platform_capabilities.includes("platform:administer") &&
                <NavEntry item={{ to: "/platform/tenant-admin", label: t("Gestion des tenants"), icon: Eye }} />}
              <NavEntry item={{ to: "/platform/commerce", label: t("Licences & facturation"), icon: BadgeEuro }} />
              <NavEntry item={{ to: "/platform/support", label: t("Support"), icon: LifeBuoy }} />
              <NavEntry item={{ to: "/platform/staff", label: t("Équipe plateforme"), icon: ShieldCheck }} />
              <NavEntry item={{ to: "/platform/logs", label: t("Événements & logs"), icon: Activity }} />
              {session.platform_capabilities.includes("platform:administer") &&
                <NavEntry item={{ to: "/platform/infrastructure", label: t("Infrastructure & stockage"), icon: Server }} />}
              <NavEntry item={{ to: "/platform/sso", label: t("SSO Google & Microsoft"), icon: KeySquare }} />
              <NavEntry item={{ to: "/platform/email", label: t("Envoi des e-mails"), icon: AtSign }} />
              <NavEntry item={{ to: "/platform/ocr", label: t("OCR des documents"), icon: ScanText }} />
              {session.platform_capabilities.includes("platform:administer") &&
                <NavEntry item={{ to: "/platform/builder", label: t("Smart Builder"), icon: BuilderIcon }} />}
              <NavEntry item={{ to: "/platform/rag", label: t("Moteur RAG"), icon: BrainCircuit }} />
              <NavEntry item={{ to: "/platform/openrouter", label: t("Fournisseurs d'IA"), icon: Route }} />
            </div>
          )}
        </nav>
        <div className="border-t border-white/10 px-3 py-3">
          <NavEntry item={{ to: "/settings", label: t("Paramètres"), icon: Settings }} />
        </div>
    </>
  );

  return (
    <div className="flex h-full">
      <aside className="relative hidden w-64 shrink-0 flex-col overflow-hidden bg-sidebar text-sidebar-foreground md:flex">
        <div className="pointer-events-none absolute -left-24 -top-24 size-64 rounded-full bg-blue-500/20 blur-3xl" aria-hidden="true" />
        <div className="pointer-events-none absolute -bottom-32 -right-24 size-64 rounded-full bg-violet-500/15 blur-3xl" aria-hidden="true" />
        <div className="relative flex min-h-0 flex-1 flex-col">{sidebar}</div>
      </aside>
      {menuOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden" role="dialog" aria-modal="true" aria-label={t("Menu")}>
          <button className="absolute inset-0 bg-black/50" aria-label={t("Fermer le menu")} onClick={() => setMenuOpen(false)} />
          <aside className="relative flex w-72 max-w-[85%] flex-col bg-sidebar text-sidebar-foreground shadow-2xl" data-testid="mobile-nav">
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
          {canConfigure && (
            <div role="tablist" aria-label={t("Mode")} className="hidden shrink-0 items-center rounded-xl border border-border/80 bg-muted/60 p-0.5 lg:flex">
              {([["work", t("Traitement"), PanelsTopLeft], ["config", t("Configuration"), SlidersHorizontal]] as const).map(([m, label, Icon]) => (
                <button key={m} role="tab" aria-selected={mode === m} onClick={() => mode !== m && switchMode(m)} data-testid={`mode-${m}`}
                        className={cn("inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition",
                                      mode === m ? (m === "config" ? "bg-amber-500 text-white shadow-sm" : "gradient-brand text-white shadow-sm") : "text-muted-foreground hover:text-foreground")}>
                  <Icon className="size-3.5" /> {label}
                </button>))}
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
        <main className="app-main flex-1 overflow-y-auto">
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
