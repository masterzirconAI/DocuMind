/** Imported spreadsheet: what each table is, which référentiel it matches, which rows are existing references. */
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Link2, Sheet, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { t } from "@/i18n";
import { useObjectTypes } from "@/hooks/queries";
import { useCan } from "@/stores/session";
import { Badge, Button, Select } from "@/components/ui/primitives";

interface SheetA {
  sheet: string; header_row: number; columns: string[]; types: Record<string, string>; row_count: number; preview: Record<string, unknown>[];
  suggestion: { object_type_id: string; object_type: string; score: number; mapping: Record<string, string> } | null;
  alternatives: { object_type_id: string; object_type: string; score: number; mapping: Record<string, string> }[];
  matches: { row: number; object_id: string; code: string; name: string; by: string }[]; matched: number; new: number;
}

export const isSpreadsheet = (ext?: string | null) => ["xlsx", "xlsm", "csv"].includes((ext ?? "").toLowerCase());

export function SpreadsheetPanel({ documentId }: { documentId: string }) {
  const q = useQuery({ queryKey: ["spreadsheet", documentId], queryFn: () => api<{ sheets: SheetA[] }>(`/documents/${documentId}/spreadsheet-analysis`) });
  if (q.isLoading) return <p className="text-xs text-muted-foreground">{t("Lecture du tableur…")}</p>;
  if (q.isError || !q.data?.sheets.length) return null;
  return <div className="space-y-3" data-testid="spreadsheet-panel">{q.data.sheets.map((s) => <SheetCard key={s.sheet} s={s} documentId={documentId} />)}</div>;
}

function SheetCard({ s, documentId }: { s: SheetA; documentId: string }) {
  const can = useCan();
  const qc = useQueryClient();
  const types = useObjectTypes();
  const [typeId, setTypeId] = useState(s.suggestion?.object_type_id ?? "");
  const [mapping, setMapping] = useState<Record<string, string>>(s.suggestion?.mapping ?? {});
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const alt = [s.suggestion, ...s.alternatives].find((x) => x?.object_type_id === typeId);
    if (alt) setMapping(alt.mapping);
  }, [typeId, s]);
  const ot = types.data?.find((x) => x.id === typeId);
  const fields = [{ v: "code", l: t("Référence") }, { v: "name", l: t("Nom") }, ...(ot?.fields ?? []).map((f) => ({ v: f.technical_name, l: f.display_name }))];
  const run = async () => {
    setBusy(true);
    try {
      const r = await api<{ created: number; updated: number; linked: number; errors: string[] }>(`/documents/${documentId}/spreadsheet-import`, {
        method: "POST", body: { sheet: s.sheet, object_type_id: typeId, mapping: Object.fromEntries(Object.entries(mapping).filter(([, v]) => v)), link: true } });
      toast.success(`${r.created} ${t("fiche(s) créée(s)")}, ${r.linked} ${t("liée(s) au document")}`);
      if (r.errors.length) toast.error(r.errors.slice(0, 3).join(" · "));
      qc.invalidateQueries({ queryKey: ["spreadsheet", documentId] });
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="rounded-lg border p-3 text-sm">
      <div className="flex items-center gap-2 font-semibold"><Sheet className="size-4 text-emerald-600" /> {s.sheet}
        <span className="text-xs font-normal text-muted-foreground">· {s.row_count} {t("ligne(s)")} · {s.columns.length} {t("colonne(s)")}</span></div>
      {s.suggestion ? (
        <p className="mt-1 flex items-center gap-1.5 text-xs"><Sparkles className="size-3.5 text-primary" />
          {t("Ce tableau correspond au référentiel")} <b>{s.suggestion.object_type}</b> — {s.matched} {t("ligne(s) déjà connue(s)")}, {s.new} {t("nouvelle(s)")}</p>
      ) : <p className="mt-1 text-xs text-muted-foreground">{t("Aucun référentiel ne correspond clairement : choisissez-en un.")}</p>}
      {s.matches.length > 0 && (
        <ul className="mt-2 max-h-28 space-y-0.5 overflow-y-auto text-xs">
          {s.matches.slice(0, 20).map((m) => (
            <li key={m.row}><span className="text-muted-foreground">{t("Ligne")} {m.row} →</span> <Link className="font-medium hover:underline" to={`/objects?id=${m.object_id}`}>{m.code} · {m.name}</Link>
              <Badge tone="neutral" className="ml-1">{m.by}</Badge></li>))}
        </ul>
      )}
      {can("business_object:create") && (
        <div className="mt-3 space-y-2">
          <Select value={typeId} onChange={(e) => setTypeId(e.target.value)} className="h-9 text-sm" aria-label={t("Référentiel")}>
            <option value="">{t("Référentiel…")}</option>{(types.data ?? []).map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
          </Select>
          {typeId && (
            <div className="grid grid-cols-2 gap-1.5 text-xs">
              {s.columns.map((c) => (
                <label key={c} className="flex items-center gap-1.5"><span className="w-28 truncate" title={c}>{c}</span>
                  <select value={mapping[c] ?? ""} onChange={(e) => setMapping({ ...mapping, [c]: e.target.value })} className="h-7 flex-1 rounded border bg-background px-1">
                    <option value="">—</option>{fields.map((f) => <option key={f.v} value={f.v}>{f.l}</option>)}</select></label>))}
            </div>
          )}
          <Button size="sm" onClick={run} loading={busy} disabled={!typeId || !Object.values(mapping).some((v) => v === "code" || v === "name")} data-testid="spreadsheet-import">
            <Link2 className="size-3.5" /> {t("Importer les lignes et lier au document")}</Button>
        </div>
      )}
    </div>
  );
}
