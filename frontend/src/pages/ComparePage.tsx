import { useSearchParams, Link } from "react-router-dom";
import { ArrowLeft, Columns2, ExternalLink, Rows2, X } from "lucide-react";
import { useState } from "react";
import { useDocument } from "@/hooks/queries";
import { cn } from "@/utils/format";
import { Button, Card, Spinner } from "@/components/ui/primitives";
import { Preview } from "@/features/viewer/Preview";
import { DocumentStatusBadge } from "@/components/StatusBadge";

function Pane({ id, index, onClose }: { id: string; index: number; onClose: () => void }) {
  const { data: doc } = useDocument(id);
  return (
    <Card className="flex min-h-0 flex-col overflow-hidden">
      <div className="flex items-center gap-2 border-b px-3 py-2 text-sm">
        <span className="flex size-5 items-center justify-center rounded bg-primary text-[11px] font-semibold text-primary-foreground">{index + 1}</span>
        <span className="min-w-0 flex-1 truncate font-medium">{doc?.title ?? "…"}</span>
        {doc && <DocumentStatusBadge status={doc.status} />}
        <Link to={`/documents/${id}`} className="rounded p-1 text-muted-foreground hover:bg-muted" title="Ouvrir"><ExternalLink className="size-4" /></Link>
        <button onClick={onClose} className="rounded p-1 text-muted-foreground hover:bg-muted" aria-label="Retirer"><X className="size-4" /></button>
      </div>
      <div className="min-h-0 flex-1">{doc ? <Preview doc={doc} version={doc.current_version} /> : <Spinner />}</div>
    </Card>
  );
}

/** Several documents on the same screen: document 1 on the left, document 2 on the right (or stacked). */
export default function ComparePage() {
  const [params, setParams] = useSearchParams();
  const ids = (params.get("ids") ?? "").split(",").filter(Boolean).slice(0, 4);
  const [stacked, setStacked] = useState(false);
  const remove = (id: string) => setParams({ ids: ids.filter((x) => x !== id).join(",") });
  return (
    <div className="flex h-[calc(100vh-7rem)] flex-col">
      <div className="mb-3 flex items-center gap-2">
        <Button asChild variant="ghost" size="sm"><Link to="/documents"><ArrowLeft /> Documents</Link></Button>
        <h1 className="text-lg font-semibold">Vue côte à côte</h1>
        <span className="text-sm text-muted-foreground">{ids.length} document(s)</span>
        <div className="ml-auto flex gap-1">
          <Button size="sm" variant={stacked ? "ghost" : "secondary"} onClick={() => setStacked(false)}><Columns2 /> Côte à côte</Button>
          <Button size="sm" variant={stacked ? "secondary" : "ghost"} onClick={() => setStacked(true)}><Rows2 /> Empilé</Button>
        </div>
      </div>
      {ids.length === 0 ? <Card className="p-10 text-center text-sm text-muted-foreground">Sélectionnez 2 à 4 documents dans la liste puis « Comparer ».</Card> : (
        <div className={cn("grid min-h-0 flex-1 gap-3", stacked ? "grid-rows-2 auto-rows-fr" : ids.length >= 3 ? "grid-cols-2 grid-rows-2" : "grid-cols-1 md:grid-cols-2")}>
          {ids.map((id, i) => <Pane key={id} id={id} index={i} onClose={() => remove(id)} />)}
        </div>)}
    </div>
  );
}
