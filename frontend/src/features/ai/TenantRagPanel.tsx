import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BrainCircuit } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { Badge, Button, Card, CardHeader, Field, Input, Switch } from "@/components/ui/primitives";

interface TenantRag {
  platform_enabled: boolean;
  active: boolean;
  defaults: { top_k: number; min_similarity: number; citations: boolean; include_metadata: boolean };
  overrides: { opt_out?: boolean; top_k?: number; min_similarity?: number; citations?: boolean; include_metadata?: boolean };
}

/** Tenant administrator: use the platform RAG engine or keep the organisation's own AI settings; tune permitted values. */
export function TenantRagPanel() {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["rag", "tenant"], queryFn: () => api<TenantRag>("/rag/tenant-settings") });
  const [f, setF] = useState<TenantRag["overrides"]>({});
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (data) setF(data.overrides); }, [data]);
  if (!data || !data.platform_enabled) return null;
  const d = data.defaults;
  const save = async () => {
    setBusy(true);
    try {
      await api("/rag/tenant-settings", { method: "PUT", body: f });
      toast.success("Réglages enregistrés");
      qc.invalidateQueries({ queryKey: ["rag"] });
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card>
      <CardHeader icon={BrainCircuit} title="Moteur RAG de la plateforme"
                  description="Lina et l'assistant documentaire utilisent les fournisseurs choisis par la plateforme. Vous pouvez ajuster quelques réglages ou garder vos propres fournisseurs."
                  actions={<Badge tone={data.active ? "green" : "neutral"}>{data.active ? "Utilisé" : "Non utilisé"}</Badge>} />
      <div className="space-y-4 px-5 pb-5">
        <label className="flex items-start justify-between gap-3 rounded-xl border border-border/80 p-3 text-sm">
          <span>
            <span className="font-medium">Utiliser le moteur de la plateforme</span>
            <span className="block text-xs text-muted-foreground">Désactivé : Lina utilise les fournisseurs configurés par votre organisation.</span>
          </span>
          <Switch checked={!f.opt_out} onChange={(v) => setF({ ...f, opt_out: !v })} label="Utiliser le moteur RAG" />
        </label>
        {!f.opt_out && (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Field label="Passages retenus" hint={`Plateforme : ${d.top_k}`}>
              <Input type="number" min={1} max={30} value={f.top_k ?? ""} placeholder={String(d.top_k)}
                     onChange={(e) => setF({ ...f, top_k: e.target.value ? Number(e.target.value) : undefined })} />
            </Field>
            <Field label="Seuil de similarité" hint={`Plateforme : ${d.min_similarity}`}>
              <Input type="number" step={0.05} min={0} max={0.95} value={f.min_similarity ?? ""} placeholder={String(d.min_similarity)}
                     onChange={(e) => setF({ ...f, min_similarity: e.target.value ? Number(e.target.value) : undefined })} />
            </Field>
            <label className="flex items-center justify-between gap-2 rounded-xl border border-border/80 p-3 text-sm">
              <span className="font-medium">Citations</span>
              <Switch checked={f.citations ?? d.citations} onChange={(v) => setF({ ...f, citations: v })} label="Citations" />
            </label>
            <label className="flex items-center justify-between gap-2 rounded-xl border border-border/80 p-3 text-sm">
              <span className="font-medium">Métadonnées</span>
              <Switch checked={f.include_metadata ?? d.include_metadata} onChange={(v) => setF({ ...f, include_metadata: v })} label="Métadonnées" />
            </label>
          </div>
        )}
        <Button loading={busy} onClick={save}>Enregistrer</Button>
      </div>
    </Card>
  );
}
