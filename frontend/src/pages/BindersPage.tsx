import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { FolderArchive, MessagesSquare, Search, Send } from "lucide-react";
import { StartDiscussionDialog, type DiscussionTarget } from "@/features/discussions/StartDiscussionDialog";
import { AssignDialog, type AssignTarget } from "@/features/assign/AssignDialog";
import { api } from "@/api/client";
import { useDocumentTypes } from "@/hooks/queries";
import { Card, EmptyState, Input, PageHeader, Select, Spinner } from "@/components/ui/primitives";

type Binder = { binder: string; document_type: string; count: number };

/** Binders (classeurs): documents grouped by the primary keyword of their type, named by the type's rule. */
export default function BindersPage() {
  const { data: types = [] } = useDocumentTypes();
  const [typeId, setTypeId] = useState("");
  const [q, setQ] = useState("");
  const [assign, setAssign] = useState<AssignTarget | null>(null);
  const [discuss, setDiscuss] = useState<DiscussionTarget | null>(null);
  const { data = [], isLoading } = useQuery({ queryKey: ["binders", typeId], queryFn: () => api<Binder[]>("/documents/binders/list", { query: { document_type_id: typeId || undefined } }) });
  const groups = useMemo(() => {
    const out: Record<string, Binder[]> = {};
    data.filter((b) => b.binder.toLowerCase().includes(q.toLowerCase())).forEach((b) => (out[b.document_type] ??= []).push(b));
    return Object.entries(out);
  }, [data, q]);
  const withRule = types.filter((t) => t.binder_rule?.key_field);
  return (
    <div>
      <PageHeader title="Classeurs" description="Documents regroupés automatiquement par mot-clé primaire (fournisseur, client, dossier…), selon les règles de nommage de chaque type."
                  actions={<>
                    <div className="relative"><Search className="absolute left-2.5 top-2.5 size-4 text-muted-foreground" />
                      <Input className="w-56 pl-8" placeholder="Rechercher un classeur" value={q} onChange={(e) => setQ(e.target.value)} /></div>
                    <Select className="w-48" value={typeId} onChange={(e) => setTypeId(e.target.value)}>
                      <option value="">Tous les types</option>{withRule.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</Select>
                  </>} />
      {isLoading ? <Spinner /> : !groups.length ? (
        <Card><EmptyState icon={FolderArchive} title="Aucun classeur"
                          description={withRule.length ? "Les classeurs apparaissent dès que des documents portent la métadonnée clé." : "Définissez un mot-clé primaire dans Administration › Types de documents › Nommage et classeur."} /></Card>
      ) : groups.map(([type, binders]) => (
        <section key={type} className="mb-6">
          <h2 className="mb-2 text-sm font-semibold text-muted-foreground">{type} <span className="font-normal">· {binders.length} classeur(s)</span></h2>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {binders.map((b) => (
              <div key={b.binder} className="group relative flex items-center gap-3 rounded-xl border bg-card p-4 transition-shadow hover:shadow-md">
                <Link to={`/documents?binder=${encodeURIComponent(b.binder)}`} className="flex min-w-0 flex-1 items-center gap-3">
                  <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-accent text-accent-foreground"><FolderArchive className="size-5" /></div>
                  <div className="min-w-0"><div className="truncate font-medium group-hover:text-primary">{b.binder}</div>
                    <div className="text-xs text-muted-foreground">{b.count} document{b.count > 1 ? "s" : ""}</div></div>
                </Link>
                <button type="button" onClick={() => setAssign({ type: "binder", ref: b.binder, label: `${b.binder} (${b.count})` })} title="Assigner le classeur"
                        aria-label="Assigner le classeur" className="rounded-md p-1.5 text-muted-foreground opacity-0 transition hover:bg-muted hover:text-primary group-hover:opacity-100 focus:opacity-100">
                  <Send className="size-4" /></button>
                <button type="button" onClick={() => setDiscuss({ type: "binder", ref: b.binder, label: `Classeur ${b.binder}` })} title="Lancer une discussion"
                        aria-label="Lancer une discussion sur le classeur" className="rounded-md p-1.5 text-muted-foreground opacity-0 transition hover:bg-muted hover:text-primary group-hover:opacity-100 focus:opacity-100">
                  <MessagesSquare className="size-4" /></button>
              </div>))}
          </div>
        </section>))}
      <AssignDialog target={assign} onClose={() => setAssign(null)} />
      <StartDiscussionDialog target={discuss} onClose={() => setDiscuss(null)} />
    </div>
  );
}
