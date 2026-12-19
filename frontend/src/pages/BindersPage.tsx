import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { FolderArchive, Search } from "lucide-react";
import { api } from "@/api/client";
import { useDocumentTypes } from "@/hooks/queries";
import { Card, EmptyState, Input, PageHeader, Select, Spinner } from "@/components/ui/primitives";

type Binder = { binder: string; document_type: string; count: number };

/** Binders (classeurs): documents grouped by the primary keyword of their type, named by the type's rule. */
export default function BindersPage() {
  const { data: types = [] } = useDocumentTypes();
  const [typeId, setTypeId] = useState("");
  const [q, setQ] = useState("");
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
              <Link key={b.binder} to={`/documents?binder=${encodeURIComponent(b.binder)}`}
                    className="group flex items-center gap-3 rounded-xl border bg-card p-4 transition-shadow hover:shadow-md">
                <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-accent text-accent-foreground"><FolderArchive className="size-5" /></div>
                <div className="min-w-0"><div className="truncate font-medium group-hover:text-primary">{b.binder}</div>
                  <div className="text-xs text-muted-foreground">{b.count} document{b.count > 1 ? "s" : ""}</div></div>
              </Link>))}
          </div>
        </section>))}
    </div>
  );
}
