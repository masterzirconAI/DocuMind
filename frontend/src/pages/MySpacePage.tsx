/**
 * « Mon espace » — the person's departments at the top, their work below, then their documents organised the way
 * people look for them: department → document type → year → month → document (e.g. RH → Fiche de paie → 2026 →
 * Décembre). A document opens in a full preview pop-up, from which it can be downloaded or sent by e-mail.
 */
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  AlertTriangle, Building2, CalendarDays, ChevronRight, ClipboardCheck, Download, ExternalLink, Eye, File, FileImage, FileSpreadsheet,
  FileText, FileType2, FolderOpen, Home, Inbox, ListChecks, Mail, UserCheck,
} from "lucide-react";
import { api, downloadFile } from "@/api/client";
import { t } from "@/i18n";
import { useDocument } from "@/hooks/queries";
import { useCan, useSessionStore } from "@/stores/session";
import { useServiceStore } from "@/stores/service";
import { cn, formatBytes } from "@/utils/format";
import { Button, Skeleton, Spinner } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";
import { DocumentStatusBadge } from "@/components/StatusBadge";
import { Preview } from "@/features/viewer/Preview";
import { MailDialog } from "@/features/documents/DocumentActionDialogs";
import type { DocumentStatus } from "@/types/api";

type Dept = { id: string; code: string; name: string; description: string | null };
type Year = { year: number; count: number; months: { month: number; count: number }[] };
type DocType = { id: string; name: string; color: string | null; icon: string | null; count: number; last: string | null; years: Year[] };
type Branch = { id: string; name: string; mine: boolean; count: number; types: DocType[] };
type Space = { departments: Dept[]; tree: Branch[]; truncated: boolean };
type Doc = {
  id: string; title: string; original_file_name: string; mime_type: string; file_size: number; page_count: number | null;
  status: DocumentStatus; period: string; document_type: { name: string; color: string | null } | null;
};
type Baskets = { baskets: { my_tasks: number; assigned: number; to_validate: number | null; attention: number } };

const lang = () => ((document.documentElement.lang || "fr").startsWith("en") ? "en-GB" : "fr-FR");
const monthName = (m: number) => new Date(2000, m - 1, 1).toLocaleDateString(lang(), { month: "long" });
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

function fileIcon(mime: string): { Icon: typeof File; tone: string } {
  if (mime === "application/pdf") return { Icon: FileType2, tone: "bg-rose-500/10 text-rose-600" };
  if (mime.startsWith("image/")) return { Icon: FileImage, tone: "bg-violet-500/10 text-violet-600" };
  if (mime.includes("sheet") || mime.includes("excel") || mime === "text/csv") return { Icon: FileSpreadsheet, tone: "bg-emerald-500/10 text-emerald-600" };
  if (mime.includes("word") || mime.startsWith("text/")) return { Icon: FileText, tone: "bg-sky-500/10 text-sky-600" };
  return { Icon: File, tone: "bg-slate-500/10 text-slate-600" };
}

export default function MySpacePage() {
  const user = useSessionStore((s) => s.session?.user);
  const can = useCan();
  const space = useQuery({ queryKey: ["my-space"], queryFn: () => api<Space>("/me/space") });
  const work = useQuery({ queryKey: ["workspace", "queues"], queryFn: () => api<Baskets>("/workspace/queues"), enabled: can("document:read") });
  const [path, setPath] = useState<{ dept?: string; type?: string; year?: number; month?: number | "all" }>({});
  const [open, setOpen] = useState<string | null>(null);

  const branch = space.data?.tree.find((b) => b.id === path.dept);
  const type = branch?.types.find((x) => x.id === path.type);
  const year = type?.years.find((y) => y.year === path.year);
  const showDocs = !!(branch && type && year && path.month);
  const docs = useQuery({
    queryKey: ["my-space", "docs", path], enabled: showDocs,
    queryFn: () => api<Doc[]>("/me/space/documents", {
      query: { service: path.dept, type: path.type, year: path.year, month: path.month === "all" ? undefined : path.month },
    }),
  });

  const crumbs = useMemo(() => {
    const c: { label: string; go: () => void }[] = [{ label: t("Mon espace"), go: () => setPath({}) }];
    if (branch) c.push({ label: branch.name, go: () => setPath({ dept: branch.id }) });
    if (type) c.push({ label: type.name, go: () => setPath({ dept: branch!.id, type: type.id }) });
    if (year) c.push({ label: String(year.year), go: () => setPath({ dept: branch!.id, type: type!.id, year: year.year }) });
    if (path.month) c.push({ label: path.month === "all" ? t("Toute l'année") : cap(monthName(path.month)), go: () => undefined });
    return c;
  }, [branch, type, year, path.month]);

  const b = work.data?.baskets;
  const tiles = [
    { label: t("Mes tâches"), value: b?.my_tasks, icon: ListChecks, tone: "bg-blue-500/10 text-blue-600" },
    { label: t("Assignés à moi"), value: b?.assigned, icon: UserCheck, tone: "bg-violet-500/10 text-violet-600" },
    { label: t("À valider"), value: b?.to_validate ?? undefined, icon: ClipboardCheck, tone: "bg-amber-500/10 text-amber-600" },
    { label: t("À traiter"), value: b?.attention, icon: AlertTriangle, tone: "bg-rose-500/10 text-rose-600" },
  ];

  return (
    <div className="space-y-6" data-testid="my-space">
      {/* ------------------------------------------------ who I am, where I belong */}
      <section className="relative overflow-hidden rounded-3xl border border-slate-200/80 bg-white px-6 py-6 shadow-[0_12px_32px_-18px_rgba(30,64,175,0.25)] dark:border-white/10 dark:bg-slate-900 sm:px-8">
        <div className="pointer-events-none absolute inset-x-0 top-0 h-1 gradient-brand" aria-hidden="true" />
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h1 className="text-[26px] font-semibold tracking-tight">{t("Mon espace")}</h1>
            <p className="mt-1 text-sm text-muted-foreground">{t("{name}, vos documents rangés par département, type, année et mois.", { name: user?.full_name.split(" ")[0] ?? "" })}</p>
          </div>
        </div>
        <div className="mt-5" data-testid="my-departments">
          <div className="mb-2 text-xs font-medium text-muted-foreground">{t("Vous êtes affecté(e) à")}</div>
          {space.isLoading ? <Skeleton className="h-10 w-72" /> : space.data?.departments.length ? (
            <div className="flex flex-wrap gap-2">
              {space.data.departments.map((d) => (
                <button key={d.id} onClick={() => setPath({ dept: d.id })} title={d.description ?? undefined}
                        className="inline-flex items-center gap-2.5 rounded-xl border border-primary/20 bg-primary/[0.06] px-3.5 py-2 text-sm font-medium text-primary transition hover:bg-primary/10">
                  <span className="flex size-7 items-center justify-center rounded-lg bg-primary/15"><Building2 className="size-4" /></span>
                  {d.name}
                </button>
              ))}
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">{t("Aucun département pour l'instant : demandez à votre administrateur de vous rattacher à un service.")}</p>
          )}
        </div>
      </section>

      {/* ------------------------------------------------ my work */}
      <section>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-base font-semibold">{t("Mon travail")}</h2>
          <Link to="/workspace" className="text-xs font-medium text-primary hover:underline">{t("Ouvrir le poste de traitement")}</Link>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {tiles.map(({ label, value, icon: I, tone }) => (
            <Link key={label} to="/workspace" className="flex items-center gap-3 rounded-2xl border bg-card p-4 transition hover:border-primary/40 hover:shadow-sm">
              <span className={cn("flex size-10 items-center justify-center rounded-xl", tone)}><I className="size-5" /></span>
              <span>
                <span className="block text-2xl font-semibold tabular-nums">{value ?? "—"}</span>
                <span className="block text-xs text-muted-foreground">{label}</span>
              </span>
            </Link>
          ))}
        </div>
      </section>

      {/* ------------------------------------------------ my documents */}
      <section className="rounded-3xl border bg-card">
        <div className="flex flex-wrap items-center gap-1 border-b px-5 py-3 text-sm" aria-label={t("Fil d'Ariane")} data-testid="my-crumbs">
          {crumbs.map((c, i) => (
            <span key={i} className="inline-flex items-center gap-1">
              {i > 0 && <ChevronRight className="size-3.5 text-muted-foreground" />}
              <button onClick={c.go} disabled={i === crumbs.length - 1}
                      className={cn("inline-flex items-center gap-1.5 rounded-md px-2 py-1", i === crumbs.length - 1 ? "font-semibold" : "text-muted-foreground hover:bg-muted hover:text-foreground")}>
                {i === 0 && <Home className="size-3.5" />}{c.label}
              </button>
            </span>
          ))}
        </div>

        <div className="p-5">
          {space.isLoading ? (
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-28 rounded-2xl" />)}</div>
          ) : !space.data?.tree.length ? (
            <Empty text={t("Aucun document à afficher pour l'instant.")} />
          ) : !branch ? (
            <Grid>
              {space.data.tree.map((d) => (
                <Tile key={d.id} onClick={() => setPath({ dept: d.id })} icon={Building2} tone={d.mine ? "bg-primary/10 text-primary" : "bg-slate-500/10 text-slate-600"}
                      title={d.name} count={d.count} badge={d.mine ? t("Mon département") : undefined}
                      sub={d.types.slice(0, 3).map((x) => x.name).join(" · ")} testid="my-dept" />
              ))}
            </Grid>
          ) : !type ? (
            <Grid>
              {branch.types.map((x) => (
                <Tile key={x.id} onClick={() => setPath({ dept: branch.id, type: x.id })} icon={FolderOpen} color={x.color}
                      title={x.name} count={x.count} sub={x.last ? `${t("Dernier")} : ${new Date(x.last).toLocaleDateString(lang(), { month: "long", year: "numeric" })}` : undefined}
                      testid="my-type" />
              ))}
            </Grid>
          ) : !year ? (
            <Grid>
              {type.years.map((y) => (
                <Tile key={y.year} onClick={() => setPath({ dept: branch.id, type: type.id, year: y.year })} icon={CalendarDays}
                      tone="bg-amber-500/10 text-amber-600" title={String(y.year)} count={y.count}
                      sub={`${y.months.length} ${t("mois")}`} testid="my-year" />
              ))}
            </Grid>
          ) : !path.month ? (
            <>
              <Grid>
                {year.months.map((m) => (
                  <Tile key={m.month} onClick={() => setPath({ ...path, month: m.month })} icon={CalendarDays} tone="bg-sky-500/10 text-sky-600"
                        title={cap(monthName(m.month))} count={m.count} testid="my-month" />
                ))}
              </Grid>
              <Button variant="outline" className="mt-4" onClick={() => setPath({ ...path, month: "all" })}>{t("Voir toute l'année")} {year.year}</Button>
            </>
          ) : docs.isLoading ? <div className="flex justify-center py-10"><Spinner /></div> : !docs.data?.length ? (
            <Empty text={t("Aucun document pour cette période.")} />
          ) : (
            <ul className="grid gap-3 lg:grid-cols-2" data-testid="my-docs">
              {docs.data.map((d) => {
                const { Icon, tone } = fileIcon(d.mime_type);
                return (
                  <li key={d.id} className="group flex items-center gap-3 rounded-2xl border bg-background p-3 transition hover:border-primary/40 hover:shadow-sm">
                    <button onClick={() => setOpen(d.id)} className="flex min-w-0 flex-1 items-center gap-3 text-left" data-testid="my-doc">
                      <span className={cn("flex size-11 shrink-0 items-center justify-center rounded-xl", tone)}><Icon className="size-5" /></span>
                      <span className="min-w-0">
                        <span className="block truncate text-sm font-semibold">{d.title}</span>
                        <span className="block truncate text-xs text-muted-foreground">
                          {cap(new Date(d.period).toLocaleDateString(lang(), { month: "long", year: "numeric" }))} · {formatBytes(d.file_size)}
                          {d.page_count ? ` · ${d.page_count} ${t("page(s)")}` : ""}
                        </span>
                      </span>
                    </button>
                    <DocumentStatusBadge status={d.status} />
                    <Button size="sm" variant="ghost" aria-label={t("Voir")} onClick={() => setOpen(d.id)}><Eye className="size-4" /></Button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </section>

      {open && <ScopedPopup id={open} service={path.dept && path.dept !== "none" ? path.dept : null} onClose={() => setOpen(null)} />}
    </div>
  );
}

function Grid({ children }: { children: React.ReactNode }) {
  return <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{children}</div>;
}

function Tile({ onClick, icon: Icon, tone, color, title, count, sub, badge, testid }: {
  onClick: () => void; icon: typeof File; tone?: string; color?: string | null; title: string; count: number; sub?: string; badge?: string; testid?: string;
}) {
  return (
    <button onClick={onClick} data-testid={testid}
            className="group flex flex-col items-start gap-3 rounded-2xl border bg-background p-4 text-left transition hover:-translate-y-0.5 hover:border-primary/40 hover:shadow-md">
      <div className="flex w-full items-start justify-between gap-2">
        <span className={cn("flex size-11 items-center justify-center rounded-xl", tone)}
              style={color ? { background: `${color}1a`, color } : undefined}><Icon className="size-5" /></span>
        <span className="rounded-full bg-muted px-2 py-0.5 text-xs font-semibold tabular-nums text-muted-foreground">{count}</span>
      </div>
      <div className="min-w-0">
        <div className="flex items-center gap-2">
          <span className="truncate font-semibold">{title}</span>
          {badge && <span className="shrink-0 rounded-full bg-primary/10 px-2 py-0.5 text-[10px] font-semibold text-primary">{badge}</span>}
        </div>
        {sub && <div className="mt-0.5 truncate text-xs text-muted-foreground">{sub}</div>}
      </div>
    </button>
  );
}

function Empty({ text }: { text: string }) {
  return (
    <div className="flex flex-col items-center py-12 text-center">
      <span className="flex size-14 items-center justify-center rounded-2xl border bg-muted/40"><Inbox className="size-6 text-muted-foreground" /></span>
      <p className="mt-3 text-sm text-muted-foreground">{text}</p>
    </div>
  );
}

/** Documents of a department are read inside that department's context (X-Service-ID), only while the pop-up is
 *  open; the person's own service selection is put back on close. */
function ScopedPopup({ id, service, onClose }: { id: string; service: string | null; onClose: () => void }) {
  const [ready, setReady] = useState(false);
  useEffect(() => {
    const previous = useServiceStore.getState().serviceId;
    useServiceStore.setState({ serviceId: service ?? previous });
    setReady(true);
    return () => { useServiceStore.setState({ serviceId: previous }); };
  }, [service]);
  return ready ? <DocumentPopup id={id} onClose={onClose} /> : null;
}

/** Full preview of one document, with download and e-mail. */
function DocumentPopup({ id, onClose }: { id: string; onClose: () => void }) {
  const can = useCan();
  const doc = useDocument(id);
  const [mail, setMail] = useState(false);
  const d = doc.data;
  return (
    <>
      <Dialog open onOpenChange={(o) => !o && onClose()} size="full" title={d?.title ?? t("Document")}
              description={d ? `${d.document_type?.name ?? t("Non classé")} · ${d.original_file_name} · ${formatBytes(d.file_size)}` : undefined}
              footer={d && (
                <div className="flex w-full flex-wrap items-center gap-2">
                  <Button variant="ghost" asChild><Link to={`/documents/${d.id}`}><ExternalLink className="size-4" /> {t("Ouvrir dans la visionneuse")}</Link></Button>
                  <span className="flex-1" />
                  {can("document:download") && (
                    <Button variant="outline" onClick={() => setMail(true)} data-testid="popup-mail"><Mail className="size-4" /> {t("Envoyer par e-mail")}</Button>
                  )}
                  {can("document:download") && (
                    <Button onClick={() => downloadFile(`/documents/${d.id}/download`, d.original_file_name).catch((e) => toast.error((e as Error).message))} data-testid="popup-download">
                      <Download className="size-4" /> {t("Télécharger")}
                    </Button>
                  )}
                </div>
              )}>
        <div className="h-[68vh] overflow-hidden rounded-xl border bg-muted/30" data-testid="doc-popup">
          {d ? <Preview doc={d} version={d.current_version} /> : <div className="flex h-full items-center justify-center"><Spinner /></div>}
        </div>
      </Dialog>
      {mail && d && <MailDialog ids={[d.id]} onClose={() => setMail(false)} />}
    </>
  );
}
