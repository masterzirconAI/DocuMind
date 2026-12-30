import { lazy, Suspense, useEffect, type ReactNode } from "react";
import { RouteError } from "@/components/RouteError";
import { createBrowserRouter, Navigate, Outlet, useLocation } from "react-router-dom";
import { refreshSession } from "@/api/client";
import { useCan, useSessionStore } from "@/stores/session";
import { AppShell } from "@/layouts/AppShell";
import { LoginPage } from "@/pages/LoginPage";
import { Spinner } from "@/components/ui/primitives";

const DashboardPage = lazy(() => import("@/pages/DashboardPage"));
const MySpacePage = lazy(() => import("@/pages/MySpacePage"));
const ExplorerPage = lazy(() => import("@/pages/ExplorerPage"));
const ConfigOverviewPage = lazy(() => import("@/pages/ConfigOverviewPage"));
const DocumentsPage = lazy(() => import("@/pages/DocumentsPage"));
const DocumentViewerPage = lazy(() => import("@/pages/DocumentViewerPage"));
const SplitReviewPage = lazy(() => import("@/pages/SplitReviewPage"));
const LinaPage = lazy(() => import("@/pages/LinaPage"));
const TasksPage = lazy(() => import("@/pages/TasksPage"));
const WorkspacePage = lazy(() => import("@/pages/WorkspacePage"));
const WorkflowsPage = lazy(() => import("@/pages/WorkflowsPage"));
const SharesPage = lazy(() => import("@/pages/SharesPage"));
const SharedPortalPage = lazy(() => import("@/pages/SharedPortalPage"));
const VerifyCertificatePage = lazy(() => import("@/pages/VerifyCertificatePage"));
const ValidationPage = lazy(() => import("@/pages/ValidationPage"));
const ProcessingPage = lazy(() => import("@/pages/ProcessingPage"));
const TrashPage = lazy(() => import("@/pages/TrashPage"));
const DocumentTypesPage = lazy(() => import("@/pages/DocumentTypesPage"));
const UsersPage = lazy(() => import("@/pages/UsersPage"));
const AuditPage = lazy(() => import("@/pages/AuditPage"));
const PlatformPage = lazy(() => import("@/pages/PlatformPage"));
const SettingsPage = lazy(() => import("@/pages/SettingsPage"));
const RoadmapPage = lazy(() => import("@/pages/RoadmapPage"));
const AIPage = lazy(() => import("@/pages/AIPage"));
const ObjectsPage = lazy(() => import("@/pages/ObjectsPage"));
const ObjectTypesPage = lazy(() => import("@/pages/ObjectTypesPage"));
const ComparePage = lazy(() => import("@/pages/ComparePage"));
const SetPasswordPage = lazy(() => import("@/pages/SetPasswordPage"));
const PlatformStaffPage = lazy(() => import("@/pages/PlatformStaffPage"));
const PilotTenantAdminPage = lazy(() => import("@/pages/PilotTenantAdminPage"));
const PilotInfrastructurePage = lazy(() => import("@/pages/PilotInfrastructurePage"));
const PilotSsoPage = lazy(() => import("@/pages/PilotSsoPage"));
const PilotSmtpPage = lazy(() => import("@/pages/PilotSmtpPage"));
const PilotOcrPage = lazy(() => import("@/pages/PilotOcrPage"));
const PilotRagPage = lazy(() => import("@/pages/PilotRagPage"));
const RetentionPage = lazy(() => import("@/pages/RetentionPage"));
const PilotOpenRouterPage = lazy(() => import("@/pages/PilotOpenRouterPage"));
const AutoProcessingSettingsPage = lazy(() => import("@/pages/AutoProcessingSettingsPage"));
const DocumentPoliciesPage = lazy(() => import("@/pages/DocumentPoliciesPage"));
const SmartBuilderPage = lazy(() => import("@/pages/SmartBuilderPage"));
const DiscussionsPage = lazy(() => import("@/pages/DiscussionsPage"));
const ExternalAssignmentPage = lazy(() => import("@/pages/ExternalAssignmentPage"));
const WritingPage = lazy(() => import("@/pages/WritingPage"));
const StorageSettingsPage = lazy(() => import("@/pages/StorageSettingsPage"));
const EmailBrandingPage = lazy(() => import("@/pages/EmailBrandingPage"));
const AboutPage = lazy(() => import("@/pages/AboutPage"));
const BindersPage = lazy(() => import("@/pages/BindersPage"));
const ReportsPage = lazy(() => import("@/pages/ReportsPage"));
const VictorPage = lazy(() => import("@/pages/VictorPage"));
const SupportPage = lazy(() => import("@/pages/SupportPage"));
const LicencesPage = lazy(() => import("@/pages/LicencesPage"));
const LogsPage = lazy(() => import("@/pages/LogsPage"));
const RequestsPage = lazy(() => import("@/pages/RequestsPage"));
const AnnouncementsPage = lazy(() => import("@/pages/AnnouncementsPage"));
const RisksPage = lazy(() => import("@/pages/RisksPage"));
const RiskSettingsPage = lazy(() => import("@/pages/RiskSettingsPage"));
const SignaturesPage = lazy(() => import("@/pages/SignaturesPage"));
const SignPage = lazy(() => import("@/pages/SignPage"));
const ServicesPage = lazy(() => import("@/pages/ServicesPage"));
const ProjectsPage = lazy(() => import("@/pages/ProjectsPage"));
const ProjectPage = lazy(() => import("@/pages/ProjectPage"));
const AgentsPage = lazy(() => import("@/pages/AgentsPage"));
const GroupsPage = lazy(() => import("@/pages/GroupsPage"));
const AutomationPage = lazy(() => import("@/pages/AutomationPage"));
const IntegrationsPage = lazy(() => import("@/pages/IntegrationsPage"));
const PilotCommercePage = lazy(() => import("@/pages/PilotCommercePage"));
const PilotSupportPage = lazy(() => import("@/pages/PilotSupportPage"));

function FullScreenLoader() {
  return (
    <div className="flex h-full items-center justify-center">
      <Spinner className="size-6" />
    </div>
  );
}

/** Restores the session from the httpOnly refresh cookie on first load. */
function RequireAuth() {
  const { session, ready, markReady } = useSessionStore();
  const location = useLocation();
  useEffect(() => {
    if (!ready) refreshSession().finally(markReady);
  }, [ready, markReady]);
  if (!ready) return <FullScreenLoader />;
  if (!session) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  return <Outlet />;
}

function RequirePerm({ perm, children }: { perm: string; children: ReactNode }) {
  const can = useCan();
  if (!can(perm)) return <Navigate to="/" replace />;
  return <>{children}</>;
}

function RequirePlatform({ children }: { children: ReactNode }) {
  const caps = useSessionStore((s) => s.session?.platform_capabilities ?? []);
  if (!caps.includes("platform:read")) return <Navigate to="/" replace />;
  return <>{children}</>;
}

function TenantHome() {
  const session = useSessionStore((s) => s.session);
  if (!session?.tenant) return <Navigate to="/platform" replace />;
  return <DashboardPage />;
}

const s = (node: ReactNode) => <Suspense fallback={<FullScreenLoader />}>{node}</Suspense>;

export const router = createBrowserRouter([{ errorElement: <RouteError />, children: [
  { path: "/login", element: <LoginPage /> },
  { path: "/about", element: s(<AboutPage />) },
  { path: "/s/:token", element: s(<SharedPortalPage />) },
  { path: "/sign/:token", element: s(<SignPage />) },
  { path: "/a/:token", element: s(<ExternalAssignmentPage />) },
  { path: "/verify/:verificationId", element: s(<VerifyCertificatePage />) },
  { path: "/invitation/:token", element: s(<SetPasswordPage purpose="invite" />) },
  { path: "/reset-password/:token", element: s(<SetPasswordPage purpose="reset" />) },
  {
    element: <RequireAuth />,
    children: [
      {
        element: <AppShell />,
        children: [
          { path: "/", element: s(<TenantHome />) },
          { path: "/documents", element: s(<RequirePerm perm="document:read"><DocumentsPage /></RequirePerm>) },
          { path: "/documents/:id", element: s(<RequirePerm perm="document:read"><DocumentViewerPage /></RequirePerm>) },
          { path: "/documents/:id/split", element: s(<RequirePerm perm="document:read"><SplitReviewPage /></RequirePerm>) },
          { path: "/lina", element: s(<RequirePerm perm="ai_assistant:read"><LinaPage /></RequirePerm>) },
          { path: "/tasks", element: s(<RequirePerm perm="workflow:read"><TasksPage /></RequirePerm>) },
          { path: "/explorer", element: s(<RequirePerm perm="document:read"><ExplorerPage /></RequirePerm>) },
          { path: "/my-space", element: s(<RequirePerm perm="document:read"><MySpacePage /></RequirePerm>) },
          { path: "/workspace", element: s(<RequirePerm perm="document:read"><WorkspacePage /></RequirePerm>) },
          { path: "/admin", element: s(<RequirePerm perm="tenant_settings:administer"><ConfigOverviewPage /></RequirePerm>) },
          { path: "/admin/workflows", element: s(<RequirePerm perm="workflow:read"><WorkflowsPage /></RequirePerm>) },
          { path: "/shares", element: s(<RequirePerm perm="document:read"><SharesPage /></RequirePerm>) },
          { path: "/validation", element: s(<RequirePerm perm="metadata:validate"><ValidationPage /></RequirePerm>) },
          { path: "/processing", element: s(<RequirePerm perm="processing:read"><ProcessingPage /></RequirePerm>) },
          { path: "/trash", element: s(<RequirePerm perm="document:delete"><TrashPage /></RequirePerm>) },
          { path: "/admin/document-types", element: s(<RequirePerm perm="document_type:read"><DocumentTypesPage /></RequirePerm>) },
          { path: "/objects", element: s(<RequirePerm perm="business_object:read"><ObjectsPage /></RequirePerm>) },
          { path: "/admin/object-types", element: s(<RequirePerm perm="object_type:read"><ObjectTypesPage /></RequirePerm>) },
          { path: "/admin/ai", element: s(<RequirePerm perm="prompt:read"><AIPage /></RequirePerm>) },
          { path: "/admin/users", element: s(<RequirePerm perm="user:read"><UsersPage /></RequirePerm>) },
          { path: "/admin/audit", element: s(<RequirePerm perm="audit:read"><AuditPage /></RequirePerm>) },
          { path: "/platform", element: s(<RequirePlatform><PlatformPage /></RequirePlatform>) },
          { path: "/platform/commerce", element: s(<RequirePlatform><PilotCommercePage /></RequirePlatform>) },
          { path: "/platform/support", element: s(<RequirePlatform><PilotSupportPage /></RequirePlatform>) },
          { path: "/platform/staff", element: s(<RequirePlatform><PlatformStaffPage /></RequirePlatform>) },
          { path: "/platform/tenant-admin", element: s(<RequirePlatform><PilotTenantAdminPage /></RequirePlatform>) },
          { path: "/platform/infrastructure", element: s(<RequirePlatform><PilotInfrastructurePage /></RequirePlatform>) },
          { path: "/platform/sso", element: s(<RequirePlatform><PilotSsoPage /></RequirePlatform>) },
          { path: "/platform/email", element: s(<RequirePlatform><PilotSmtpPage /></RequirePlatform>) },
          { path: "/platform/ocr", element: s(<RequirePlatform><PilotOcrPage /></RequirePlatform>) },
          { path: "/platform/rag", element: s(<RequirePlatform><PilotRagPage /></RequirePlatform>) },
          { path: "/platform/openrouter", element: s(<RequirePlatform><PilotOpenRouterPage /></RequirePlatform>) },
          { path: "/platform/logs", element: s(<RequirePlatform><LogsPage platform /></RequirePlatform>) },
          { path: "/compare", element: s(<RequirePerm perm="document:read"><ComparePage /></RequirePerm>) },
          { path: "/admin/retention", element: s(<RequirePerm perm="tenant_settings:administer"><RetentionPage /></RequirePerm>) },
          { path: "/admin/auto-processing", element: s(<RequirePerm perm="tenant_settings:administer"><AutoProcessingSettingsPage /></RequirePerm>) },
          { path: "/admin/document-policies", element: s(<RequirePerm perm="tenant_settings:administer"><DocumentPoliciesPage /></RequirePerm>) },
          { path: "/admin/builder", element: s(<RequirePerm perm="tenant_settings:administer"><SmartBuilderPage /></RequirePerm>) },
          { path: "/platform/builder", element: s(<RequirePlatform><SmartBuilderPage pilot /></RequirePlatform>) },
          { path: "/platform/builder/:tenantId", element: s(<RequirePlatform><SmartBuilderPage pilot /></RequirePlatform>) },
          { path: "/discussions", element: s(<RequirePerm perm="document:read"><DiscussionsPage /></RequirePerm>) },
          { path: "/write", element: s(<RequirePerm perm="document:create"><WritingPage /></RequirePerm>) },
          { path: "/admin/storage", element: s(<RequirePerm perm="tenant_settings:administer"><StorageSettingsPage /></RequirePerm>) },
          { path: "/admin/branding", element: s(<RequirePerm perm="tenant_settings:administer"><EmailBrandingPage /></RequirePerm>) },
          { path: "/binders", element: s(<RequirePerm perm="document:read"><BindersPage /></RequirePerm>) },
          { path: "/reports", element: s(<RequirePerm perm="report:read"><ReportsPage /></RequirePerm>) },
          { path: "/victor", element: s(<RequirePerm perm="ai_assistant:read"><VictorPage /></RequirePerm>) },
          { path: "/support", element: s(<SupportPage />) },
          { path: "/licences", element: s(<LicencesPage />) },
          { path: "/requests", element: s(<RequirePerm perm="document:read"><RequestsPage /></RequirePerm>) },
          { path: "/announcements", element: s(<AnnouncementsPage />) },
          { path: "/risks", element: s(<RequirePerm perm="risk:read"><RisksPage /></RequirePerm>) },
          { path: "/admin/risks", element: s(<RequirePerm perm="risk:administer"><RiskSettingsPage /></RequirePerm>) },
          { path: "/signatures", element: s(<RequirePerm perm="document:read"><SignaturesPage /></RequirePerm>) },
          { path: "/projects", element: s(<RequirePerm perm="project:read"><ProjectsPage /></RequirePerm>) },
          { path: "/projects/:id", element: s(<RequirePerm perm="project:read"><ProjectPage /></RequirePerm>) },
          { path: "/agents", element: s(<RequirePerm perm="ai_assistant:read"><AgentsPage /></RequirePerm>) },
          { path: "/admin/logs", element: s(<RequirePerm perm="audit:read"><LogsPage /></RequirePerm>) },
          { path: "/admin/groups", element: s(<RequirePerm perm="group:read"><GroupsPage /></RequirePerm>) },
          { path: "/admin/services", element: s(<RequirePerm perm="service:read"><ServicesPage /></RequirePerm>) },
          { path: "/admin/automation", element: s(<RequirePerm perm="tenant_settings:administer"><AutomationPage /></RequirePerm>) },
          { path: "/admin/integrations", element: s(<RequirePerm perm="connector:read"><IntegrationsPage /></RequirePerm>) },
          { path: "/settings", element: s(<SettingsPage />) },
          { path: "/roadmap", element: s(<RoadmapPage />) },
          { path: "*", element: <Navigate to="/" replace /> },
        ],
      },
    ],
  },
]}]);
