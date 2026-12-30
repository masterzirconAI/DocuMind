import { Link } from "react-router-dom";
import {
  AlertTriangle, Archive, BrainCircuit, Building2, CheckCircle2, Cpu, FileText, GitBranch, HardDrive, Mail, Plug, ScrollText, Shapes, ShieldCheck, Timer, Users,
  Hammer, BadgeEuro,
} from "lucide-react";
import { useDashboard } from "@/hooks/queries";
import { useFeatures } from "@/hooks/features";
import { useCan, useSessionStore } from "@/stores/session";
import { Card, CardHeader, Skeleton } from "@/components/ui/primitives";
import { Stat, lang } from "@/features/home/stats";
import { cn, formatBytes } from "@/utils/format";
import { t } from "@/i18n";

type Entry = { to: string; label: string; text: string; icon: typeof FileText; perm: string; module?: string };

const SECTIONS: { title: string; items: Entry[] }[] = [
  { title: t("Modèle documentaire"), items: [
    { to: "/admin/builder", label: t("Smart Builder"), text: t("Décrire votre activité, l'IA prépare types et circuits"), icon: Hammer, perm: "tenant_settings:administer" },
    { to: "/admin/document-types", label: t("Types documentaires"), text: t("Facture, contrat… et leurs champs"), icon: Shapes, perm: "document_type:create" },
    { to: "/admin/workflows", label: t("Workflows"), text: t("Circuits de validation et d'approbation"), icon: GitBranch, perm: "workflow:create", module: "workflows" },
    { to: "/admin/retention", label: t("Conservation"), text: t("Durées légales et archivage"), icon: Archive, perm: "tenant_settings:administer" },
  ] },
  { title: t("Accès & organisation"), items: [
    { to: "/admin/users", label: t("Utilisateurs & rôles"), text: t("Inviter, attribuer des rôles"), icon: Users, perm: "user:read" },
    { to: "/admin/groups", label: t("Groupes de sécurité"), text: t("Qui voit quels documents"), icon: ShieldCheck, perm: "group:read" },
    { to: "/admin/services", label: t("Services"), text: t("Directions, départements, équipes"), icon: Building2, perm: "service:read" },
  ] },
  { title: t("Connexions"), items: [
    { to: "/admin/integrations", label: t("Intégrations"), text: t("Messagerie, SharePoint, scanners…"), icon: Plug, perm: "connector:read" },
    { to: "/admin/ai", label: t("Intelligence IA"), text: t("Modèles, consignes et consommation"), icon: BrainCircuit, perm: "prompt:read" },
    { to: "/admin/storage", label: t("Stockage des fichiers"), text: t("Où sont rangés vos fichiers"), icon: HardDrive, perm: "tenant_settings:administer" },
    { to: "/admin/branding", label: t("E-mails & logo"), text: t("Votre identité dans les messages"), icon: Mail, perm: "tenant_settings:administer" },
  ] },
  { title: t("Contrôle"), items: [
    { to: "/processing", label: t("Traitements techniques"), text: t("OCR, extraction, reprises"), icon: Cpu, perm: "processing:read" },
    { to: "/admin/audit", label: t("Journal d'audit"), text: t("Qui a fait quoi, quand"), icon: ScrollText, perm: "audit:read" },
    { to: "/licences", label: t("Licences & panier"), text: t("Modules et utilisateurs supplémentaires"), icon: BadgeEuro, perm: "tenant_settings:administer" },
  ] },
];

/** Entry page of the configuration space: the organisation's health and a map of every setting. */
export default function ConfigOverviewPage() {
  const tenant = useSessionStore((s) => s.session?.tenant);
  const can = useCan();
  const hasModule = useFeatures();
  const { data, isLoading } = useDashboard();
  const storagePct = data?.storage_quota_bytes ? Math.min(100, (data.storage_bytes / data.storage_quota_bytes) * 100) : null;
  const usersPct = data?.users_quota ? Math.min(100, (data.users / data.users_quota) * 100) : null;
  const onlyUnclassified = !!data && data.by_type.length === 1 && /non class/i.test(data.by_type[0].name);

  return (
    <div className="space-y-6" data-testid="config-overview">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{t("Configuration de {name}", { name: tenant?.name ?? "" })}</h1>
        <p className="mt-1 text-sm text-muted-foreground">{t("L'état de votre organisation et tous ses réglages. Vos utilisateurs travaillent dans le centre de traitement.")}</p>
      </div>

      {isLoading || !data ? <Skeleton className="h-28" /> : (
        <Card className="grid divide-y overflow-hidden sm:grid-cols-2 sm:divide-y-0 xl:grid-cols-4 xl:divide-x [&>*:nth-child(2)]:sm:border-l [&>*:nth-child(3)]:sm:border-t [&>*:nth-child(4)]:sm:border-l [&>*:nth-child(4)]:sm:border-t xl:[&>*]:!border-t-0">
          <Stat icon={HardDrive} tone="bg-violet-500/10 text-violet-600" label={t("Stockage utilisé")} value={formatBytes(data.storage_bytes)} meter={storagePct}
                sub={storagePct !== null ? t("{pct} % de {size}", { pct: storagePct.toFixed(1), size: formatBytes(data.storage_quota_bytes) }) : undefined} />
          <Stat icon={Users} tone="bg-emerald-500/10 text-emerald-600" label={t("Utilisateurs")} value={data.users} meter={usersPct}
                sub={data.users_quota ? t("sur {n} licences", { n: data.users_quota }) : undefined} to={can("user:read") ? "/admin/users" : undefined} />
          <Stat icon={FileText} tone="bg-blue-500/10 text-blue-600" label={t("Documents")} value={data.documents_total.toLocaleString(lang())}
                sub={t("{n} publiés", { n: data.by_status.published })} />
          <Stat icon={AlertTriangle} tone={data.failed_jobs ? "bg-destructive/10 text-destructive" : "bg-slate-500/10 text-slate-500"} label={t("Étapes en échec")} value={data.failed_jobs}
                sub={data.ocr_avg_ms ? t("OCR moyen : {s} s", { s: (data.ocr_avg_ms / 1000).toFixed(1) }) : undefined} to={can("processing:read") ? "/processing?status=failed" : undefined} />
        </Card>
      )}

      {data && (
        <div className={cn("flex items-center gap-2 rounded-xl px-4 py-2.5 text-sm", data.failed_jobs ? "bg-destructive/10 text-destructive" : "bg-success/10 text-success")}>
          {data.failed_jobs ? <AlertTriangle className="size-4" /> : <CheckCircle2 className="size-4" />}
          {data.failed_jobs ? t("{n} traitement(s) à reprendre", { n: data.failed_jobs }) : t("Tous les traitements fonctionnent")}
          <span className="ml-auto flex items-center gap-1 text-xs opacity-80"><Timer className="size-3.5" /> {t("{n} en cours", { n: data.by_status.processing ?? 0 })}</span>
        </div>
      )}

      {onlyUnclassified && can("document_type:create") && (
        <Card className="flex flex-wrap items-center gap-4 p-5">
          <span className="flex size-11 items-center justify-center rounded-2xl bg-primary/10 text-primary"><Shapes className="size-5" /></span>
          <div className="min-w-0 flex-1">
            <p className="text-sm font-medium">{t("Vos {n} documents ne sont pas encore classés", { n: data!.by_type[0].count })}</p>
            <p className="text-xs text-muted-foreground">{t("Créez vos types (facture, contrat…) : l'IA les reconnaîtra ensuite toute seule.")}</p>
          </div>
          <Link to="/admin/document-types" className="text-sm font-medium text-primary hover:underline">{t("Créer mes types de documents")}</Link>
        </Card>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        {SECTIONS.map((sec) => {
          const items = sec.items.filter((i) => can(i.perm) && hasModule(i.module));
          if (!items.length) return null;
          return (
            <Card key={sec.title}>
              <CardHeader title={sec.title} />
              <ul className="divide-y">
                {items.map((i) => (
                  <li key={i.to}>
                    <Link to={i.to} className="flex items-center gap-3 px-5 py-3 transition-colors hover:bg-muted/50">
                      <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-amber-500/10 text-amber-600"><i.icon className="size-4" /></span>
                      <span className="min-w-0 flex-1">
                        <span className="block text-sm font-medium">{i.label}</span>
                        <span className="block truncate text-xs text-muted-foreground">{i.text}</span>
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            </Card>
          );
        })}
      </div>
    </div>
  );
}
