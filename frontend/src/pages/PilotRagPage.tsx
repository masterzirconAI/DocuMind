import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, AlertTriangle, BrainCircuit, CheckCircle2, Database, Gauge, KeyRound, Layers, Link2, Pencil, Plus, RefreshCw, Search, Server, Trash2, Wand2, XCircle, Zap } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { cn, formatDateTime } from "@/utils/format";
import { Badge, Button, Card, CardHeader, Field, FormSection, Input, PageHeader, Select, StatCard, Switch } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";

type Kind = "openai" | "anthropic" | "azure_openai" | "gemini" | "ollama" | "openai_compatible";
interface KindMeta { name: string; needs_key: boolean; embeddings: boolean; base_url: string | null; chat_example: string; embedding_example: string | null }
interface Provider { id: string; kind: Kind; kind_name: string; name: string; base_url: string | null; api_version: string | null; chat_model: string | null;
  embedding_model: string | null; enabled: boolean; has_secret: boolean; secret_hint?: string | null; input_price: number | null; output_price: number | null;
  last_test?: { status: string; at: string; detail: Record<string, { status: string; detail?: string } | null> } | null }
interface Settings { enabled: boolean; llm_provider_id: string | null; llm_model: string | null; fallback_provider_id: string | null; fallback_model: string | null;
  temperature: number; max_tokens: number; embedding: { provider_id: string | null; model: string | null; dimensions: number | null; batch_size: number; max_input_chars: number; strategy: string };
  retrieval: { chunk_size: number; chunk_overlap: number; top_k: number; min_similarity: number; hybrid: boolean; rerank: boolean; max_context_chars: number; include_metadata: boolean; citations: boolean };
  version: number; embedding_version: number }
interface Payload { settings: Settings; providers: Provider[]; kinds: Record<Kind, KindMeta>; status: { state: "disabled" | "degraded" | "active"; label: string } }
interface Monitoring { indexed_documents: number; live_documents: number; pending_documents: number; chunks: number; embedded_chunks: number; embedded_documents: number;
  failed_indexing_7d: number; requests_30d: number; input_tokens_30d: number; output_tokens_30d: number; embedding_tokens_30d: number; estimated_cost_30d: number;
  avg_latency_ms: number | null; fallbacks_30d: number; last_indexing_at: string | null; active_provider: string | null; embedding_provider: string | null;
  errors: { at: string; kind: string; provider: string; model: string | null; error: string | null; tenant: string | null }[]; top_tenants: { tenant: string | null; requests: number }[] }

const nf = new Intl.NumberFormat("fr-FR");

export default function PilotRagPage() {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["platform", "rag"], queryFn: () => api<Payload>("/platform/rag/settings") });
  const mon = useQuery({ queryKey: ["platform", "rag", "monitoring"], queryFn: () => api<Monitoring>("/platform/rag/monitoring"), refetchInterval: 30_000 });
  const [s, setS] = useState<Settings | null>(null);
  const [edit, setEdit] = useState<Partial<Provider> | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (data) setS(structuredClone(data.settings)); }, [data]);
  if (!data || !s) return null;
  const prov = data.providers;
  const chatProviders = prov.filter((p) => p.chat_model);
  const embProviders = prov.filter((p) => p.embedding_model && data.kinds[p.kind].embeddings);
  const embChanged = JSON.stringify([s.embedding.provider_id, s.embedding.model, s.embedding.dimensions]) !== JSON.stringify([data.settings.embedding.provider_id, data.settings.embedding.model, data.settings.embedding.dimensions]);
  const r = s.retrieval;
  const save = async () => {
    setBusy(true);
    try {
      const out = await api<{ reindex_queued: number }>("/platform/rag/settings", { method: "PUT", body: s });
      toast.success(out.reindex_queued ? `Paramètres enregistrés — réindexation de ${nf.format(out.reindex_queued)} document(s) lancée` : "Paramètres enregistrés");
      qc.invalidateQueries({ queryKey: ["platform", "rag"] });
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  const test = async (p: Provider) => {
    try {
      const res = await api<{ status: string; chat: { status: string; detail?: string; latency_ms?: number } | null; embedding: { status: string; detail?: string; dimensions?: number } | null }>(`/platform/rag/providers/${p.id}/test`, { method: "POST" });
      if (res.status === "ok") toast.success(`${p.name} répond${res.chat?.latency_ms ? ` (${res.chat.latency_ms} ms)` : ""}${res.embedding?.dimensions ? ` · embeddings ${res.embedding.dimensions} dimensions` : ""}`);
      else toast.error(`${p.name} : ${res.chat?.detail ?? res.embedding?.detail ?? "échec"}`);
      qc.invalidateQueries({ queryKey: ["platform", "rag"] });
    } catch (e) { toast.error((e as Error).message); }
  };
  const remove = async (p: Provider) => {
    try { await api(`/platform/rag/providers/${p.id}`, { method: "DELETE" }); toast.success("Fournisseur supprimé"); qc.invalidateQueries({ queryKey: ["platform", "rag"] }); }
    catch (e) { toast.error((e as Error).message); }
  };
  const reindex = async () => {
    try { const out = await api<{ queued: number }>("/platform/rag/reindex", { method: "POST" }); toast.success(`Réindexation lancée : ${nf.format(out.queued)} document(s)`); }
    catch (e) { toast.error((e as Error).message); }
  };
  const m = mon.data;
  const st = data.status;
  return (
    <div className="space-y-6 pb-24">
      <PageHeader title="Moteur RAG" description="Configuration IA de la plateforme : fournisseurs, embeddings et recherche augmentée utilisés par Lina et l'assistant documentaire." />

      <Card className={cn("overflow-hidden", st.state === "active" && "ring-2 ring-primary/30")}>
        <div className="flex flex-wrap items-center gap-4 p-5">
          <span className={cn("flex size-12 items-center justify-center rounded-2xl", s.enabled ? "gradient-brand text-white" : "bg-muted text-muted-foreground")}><BrainCircuit className="size-6" /></span>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2 font-semibold">Moteur RAG de la plateforme
              <Badge tone={st.state === "active" ? "green" : st.state === "degraded" ? "amber" : "neutral"}>{st.state === "active" ? "Actif" : st.state === "degraded" ? "Incomplet" : "Désactivé"}</Badge></div>
            <p className="text-sm text-muted-foreground">{st.label}</p>
          </div>
          <Switch checked={s.enabled} onChange={(v) => setS({ ...s, enabled: v })} label="Activer le moteur RAG" />
        </div>
      </Card>

      {m && (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <StatCard label={m.embedding_provider ? "Documents vectorisés" : "Documents indexés"} value={`${nf.format(m.embedding_provider ? m.embedded_documents : m.indexed_documents)} / ${nf.format(m.live_documents)}`} icon={Database} tone="violet"
                    hint={`${nf.format(m.chunks)} passages · ${nf.format(m.embedded_chunks)} vectorisés · ${nf.format(m.pending_documents)} en attente`}
                    progress={m.live_documents ? (100 * (m.embedding_provider ? m.embedded_documents : m.indexed_documents)) / m.live_documents : undefined} />
          <StatCard label="Requêtes (30 j)" value={nf.format(m.requests_30d)} icon={Zap} tone="blue" hint={m.avg_latency_ms ? `Temps moyen ${nf.format(m.avg_latency_ms)} ms` : "Aucune requête"} />
          <StatCard label="Tokens (30 j)" value={nf.format(m.input_tokens_30d + m.output_tokens_30d + m.embedding_tokens_30d)} icon={Activity} tone="cyan"
                    hint={`Coût estimé ${new Intl.NumberFormat("fr-FR", { style: "currency", currency: "USD" }).format(m.estimated_cost_30d)}`} />
          <StatCard label="Incidents" value={m.failed_indexing_7d + m.fallbacks_30d} icon={AlertTriangle} tone={m.failed_indexing_7d ? "rose" : "emerald"}
                    hint={`${m.failed_indexing_7d} indexation(s) en échec (7 j) · ${m.fallbacks_30d} bascule(s) de secours`} />
        </div>)}

      <Card>
        <CardHeader icon={Server} title="Fournisseurs IA" description="Clés chiffrées, jamais réaffichées. Testez chaque fournisseur avant de l'utiliser."
                    actions={<Button size="sm" onClick={() => setEdit({ kind: "openai", enabled: true })}><Plus /> Ajouter</Button>} />
        <div className="grid gap-3 px-5 pb-5 md:grid-cols-2 xl:grid-cols-3">
          {prov.length === 0 && <p className="text-sm text-muted-foreground">Aucun fournisseur. Ajoutez-en un pour activer le moteur.</p>}
          {prov.map((p) => {
            const isDefault = s.llm_provider_id === p.id, isFb = s.fallback_provider_id === p.id, isEmb = s.embedding.provider_id === p.id;
            return (
              <div key={p.id} className={cn("rounded-xl border p-4", isDefault ? "border-primary/50 bg-primary/[0.03]" : "border-border/80", !p.enabled && "opacity-60")}>
                <div className="flex items-start gap-3">
                  <span className="flex size-9 items-center justify-center rounded-lg bg-muted"><BrainCircuit className="size-4" /></span>
                  <div className="min-w-0 flex-1">
                    <div className="truncate font-medium">{p.name}</div>
                    <div className="text-xs text-muted-foreground">{p.kind_name}{p.has_secret ? ` · clé ${p.secret_hint ?? "••••"}` : ""}</div>
                  </div>
                  {p.last_test && (p.last_test.status === "ok" ? <CheckCircle2 className="size-4 text-success" aria-label="Test réussi" /> : <XCircle className="size-4 text-destructive" aria-label="Test échoué" />)}
                </div>
                <div className="mt-3 space-y-1 text-xs">
                  {p.chat_model && <div><span className="text-muted-foreground">Génération :</span> <span className="font-mono">{p.chat_model}</span></div>}
                  {p.embedding_model && <div><span className="text-muted-foreground">Embeddings :</span> <span className="font-mono">{p.embedding_model}</span></div>}
                </div>
                <div className="mt-3 flex flex-wrap gap-1">{isDefault && <Badge tone="blue">Par défaut</Badge>}{isFb && <Badge tone="amber">Secours</Badge>}{isEmb && <Badge tone="green">Embeddings</Badge>}</div>
                <div className="mt-3 flex gap-1">
                  <Button size="sm" variant="outline" onClick={() => test(p)}><Wand2 /> Tester</Button>
                  <Button size="sm" variant="ghost" onClick={() => setEdit(p)} aria-label="Modifier"><Pencil /></Button>
                  <Button size="sm" variant="ghost" onClick={() => remove(p)} aria-label="Supprimer"><Trash2 /></Button>
                </div>
              </div>);
          })}
        </div>
      </Card>

      <div className="grid gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader icon={Zap} title="Génération des réponses" description="Fournisseur par défaut et secours. Toute bascule est journalisée." />
          <div className="grid gap-4 px-5 pb-5 sm:grid-cols-2">
            <Field label="Fournisseur par défaut" required><Select value={s.llm_provider_id ?? ""} onChange={(e) => setS({ ...s, llm_provider_id: e.target.value || null, llm_model: null })}>
              <option value="">— Choisir —</option>{chatProviders.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select></Field>
            <Field label="Modèle" hint="Vide : le modèle du fournisseur."><Input value={s.llm_model ?? ""} placeholder={prov.find((p) => p.id === s.llm_provider_id)?.chat_model ?? ""} onChange={(e) => setS({ ...s, llm_model: e.target.value || null })} /></Field>
            <Field label="Fournisseur de secours" optional><Select value={s.fallback_provider_id ?? ""} onChange={(e) => setS({ ...s, fallback_provider_id: e.target.value || null, fallback_model: null })}>
              <option value="">Aucun</option>{chatProviders.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select></Field>
            <Field label="Modèle de secours" optional><Input value={s.fallback_model ?? ""} placeholder={prov.find((p) => p.id === s.fallback_provider_id)?.chat_model ?? ""} onChange={(e) => setS({ ...s, fallback_model: e.target.value || null })} /></Field>
            <Field label="Température" hint="Bas = réponses factuelles."><Input type="number" step={0.1} min={0} max={1.5} value={s.temperature} onChange={(e) => setS({ ...s, temperature: Number(e.target.value) })} /></Field>
            <Field label="Longueur maximale de réponse" hint="En tokens."><Input type="number" min={128} max={8000} value={s.max_tokens} onChange={(e) => setS({ ...s, max_tokens: Number(e.target.value) })} /></Field>
          </div>
        </Card>
        <Card>
          <CardHeader icon={Layers} title="Embeddings" description="Indépendants du fournisseur de génération. Un changement de modèle lance une réindexation contrôlée." />
          <div className="grid gap-4 px-5 pb-5 sm:grid-cols-2">
            <Field label="Fournisseur"><Select value={s.embedding.provider_id ?? ""} onChange={(e) => setS({ ...s, embedding: { ...s.embedding, provider_id: e.target.value || null, model: null } })}>
              <option value="">Aucun (recherche par mots-clés)</option>{embProviders.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select></Field>
            <Field label="Modèle"><Input value={s.embedding.model ?? ""} placeholder={prov.find((p) => p.id === s.embedding.provider_id)?.embedding_model ?? ""} onChange={(e) => setS({ ...s, embedding: { ...s.embedding, model: e.target.value || null } })} /></Field>
            <Field label="Dimensions" optional hint="Vérifiées à chaque calcul."><Input type="number" value={s.embedding.dimensions ?? ""} onChange={(e) => setS({ ...s, embedding: { ...s.embedding, dimensions: e.target.value ? Number(e.target.value) : null } })} /></Field>
            <Field label="Taille des lots"><Input type="number" min={1} max={256} value={s.embedding.batch_size} onChange={(e) => setS({ ...s, embedding: { ...s.embedding, batch_size: Number(e.target.value) } })} /></Field>
            <Field label="Entrée maximale" hint="Caractères par passage envoyé."><Input type="number" value={s.embedding.max_input_chars} onChange={(e) => setS({ ...s, embedding: { ...s.embedding, max_input_chars: Number(e.target.value) } })} /></Field>
            <Field label="Stratégie"><Select value={s.embedding.strategy} onChange={(e) => setS({ ...s, embedding: { ...s.embedding, strategy: e.target.value } })}>
              <option value="on_ingest">À l'arrivée de chaque document</option><option value="manual">Sur demande (réindexation)</option></Select></Field>
            {embChanged && <p className="flex items-start gap-2 rounded-lg bg-amber-500/10 p-3 text-xs text-amber-700 dark:text-amber-300 sm:col-span-2"><AlertTriangle className="mt-0.5 size-3.5 shrink-0" />
              Les vecteurs de l'ancien modèle ne seront pas mélangés aux nouveaux : tous les documents seront réindexés à l'enregistrement.</p>}
          </div>
        </Card>
      </div>

      <Card>
        <CardHeader icon={Search} title="Recherche et contexte" description="Valeurs par défaut ; l'administrateur d'une organisation peut ajuster le nombre de passages, le seuil, les citations et les métadonnées." />
        <div className="grid gap-4 px-5 pb-5 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Taille des passages" hint="Caractères."><Input type="number" min={200} max={4000} value={r.chunk_size} onChange={(e) => setS({ ...s, retrieval: { ...r, chunk_size: Number(e.target.value) } })} /></Field>
          <Field label="Chevauchement" hint="Moins de la moitié de la taille."><Input type="number" min={0} value={r.chunk_overlap} onChange={(e) => setS({ ...s, retrieval: { ...r, chunk_overlap: Number(e.target.value) } })} aria-invalid={r.chunk_overlap * 2 > r.chunk_size} /></Field>
          <Field label="Passages retenus (top-K)"><Input type="number" min={1} max={30} value={r.top_k} onChange={(e) => setS({ ...s, retrieval: { ...r, top_k: Number(e.target.value) } })} /></Field>
          <Field label="Seuil de similarité" hint="0 à 0,95."><Input type="number" step={0.05} min={0} max={0.95} value={r.min_similarity} onChange={(e) => setS({ ...s, retrieval: { ...r, min_similarity: Number(e.target.value) } })} /></Field>
          <Field label="Contexte maximal" hint="Caractères envoyés au modèle."><Input type="number" min={2000} max={120000} value={r.max_context_chars} onChange={(e) => setS({ ...s, retrieval: { ...r, max_context_chars: Number(e.target.value) } })} /></Field>
          {([["hybrid", "Recherche hybride", "Sens + mots-clés (fusion RRF)"], ["rerank", "Reclassement", "Reclassement lexical des passages"],
             ["include_metadata", "Métadonnées", "Titre, type et pages dans le contexte"], ["citations", "Citations", "Sources numérotées vérifiées"]] as const).map(([k, l, h]) => (
            <label key={k} className="flex items-start justify-between gap-3 rounded-xl border border-border/80 p-3 text-sm">
              <span><span className="font-medium">{l}</span><span className="block text-xs text-muted-foreground">{h}</span></span>
              <Switch checked={r[k]} onChange={(v) => setS({ ...s, retrieval: { ...r, [k]: v } })} label={l} />
            </label>))}
        </div>
      </Card>

      {m && (
        <Card>
          <CardHeader icon={Gauge} title="Supervision" description={`Fournisseur actif : ${m.active_provider ?? "—"} · Embeddings : ${m.embedding_provider ?? "—"} · Dernière indexation : ${m.last_indexing_at ? formatDateTime(m.last_indexing_at) : "—"}`}
                      actions={<Button size="sm" variant="outline" onClick={reindex} disabled={!data.settings.enabled}><RefreshCw /> Réindexer tout</Button>} />
          <div className="grid gap-6 px-5 pb-5 lg:grid-cols-[1fr_280px]">
            <div>
              <div className="mb-2 text-sm font-medium">Dernières erreurs</div>
              {m.errors.length === 0 ? <p className="text-sm text-muted-foreground">Aucune erreur.</p> : (
                <ul className="max-h-64 divide-y divide-border/60 overflow-y-auto rounded-xl border border-border/80 text-sm">
                  {m.errors.map((e, i) => (
                    <li key={i} className="px-3 py-2"><div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground"><Badge tone="red">{e.kind}</Badge>{e.provider}{e.model ? ` · ${e.model}` : ""}{e.tenant ? ` · ${e.tenant}` : ""} · {formatDateTime(e.at)}</div>
                      <div className="truncate">{e.error}</div></li>))}
                </ul>)}
            </div>
            <div>
              <div className="mb-2 text-sm font-medium">Organisations les plus actives (30 j)</div>
              {m.top_tenants.length === 0 ? <p className="text-sm text-muted-foreground">—</p> : m.top_tenants.map((t, i) => (
                <div key={i} className="flex justify-between border-b border-border/50 py-1.5 text-sm last:border-0"><span>{t.tenant ?? "—"}</span><b className="tabular-nums">{nf.format(t.requests)}</b></div>))}
            </div>
          </div>
        </Card>)}

      <div className="fixed inset-x-0 bottom-0 z-30 border-t border-border/70 bg-card/90 backdrop-blur md:left-64">
        <div className="flex items-center justify-end gap-3 py-3 pl-6 pr-6 sm:pr-48">
          <span className="mr-auto text-sm text-muted-foreground">Version {data.settings.version} · espace vectoriel n° {data.settings.embedding_version}</span>
          <Button variant="outline" onClick={() => setS(structuredClone(data.settings))}>Annuler</Button>
          <Button loading={busy} onClick={save} disabled={r.chunk_overlap * 2 > r.chunk_size}>Enregistrer</Button>
        </div>
      </div>
      {edit && <ProviderEditor initial={edit} kinds={data.kinds} onClose={() => setEdit(null)} />}
    </div>
  );
}

function ProviderEditor({ initial, kinds, onClose }: { initial: Partial<Provider>; kinds: Record<Kind, KindMeta>; onClose: () => void }) {
  const qc = useQueryClient();
  const [f, setF] = useState<Partial<Provider>>(initial);
  const [secret, setSecret] = useState("");
  const [busy, setBusy] = useState(false);
  const k = kinds[(f.kind ?? "openai") as Kind];
  const save = async () => {
    setBusy(true);
    try {
      await api("/platform/rag/providers", { method: "PUT", body: { id: f.id ?? null, kind: f.kind, name: f.name, base_url: f.base_url || null, api_version: f.api_version || null,
        chat_model: f.chat_model || null, embedding_model: f.embedding_model || null, enabled: f.enabled ?? true, secret: secret || null,
        input_price: f.input_price ?? null, output_price: f.output_price ?? null } });
      toast.success("Fournisseur enregistré");
      qc.invalidateQueries({ queryKey: ["platform", "rag"] });
      onClose();
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} size="lg" title={f.id ? `Modifier ${f.name}` : "Nouveau fournisseur IA"}
            footer={<div className="flex w-full justify-end gap-2"><Button variant="outline" onClick={onClose}>Annuler</Button><Button loading={busy} disabled={!f.name} onClick={save}>Enregistrer</Button></div>}>
      <div className="space-y-5">
        <FormSection title="Fournisseur" icon={BrainCircuit}>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Type" required><Select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value as Kind, embedding_model: kinds[e.target.value as Kind].embeddings ? f.embedding_model : null })}>
              {(Object.keys(kinds) as Kind[]).map((x) => <option key={x} value={x}>{kinds[x].name}</option>)}</Select></Field>
            <Field label="Nom affiché" required><Input value={f.name ?? ""} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder={k.name} /></Field>
            <Field label="Adresse du service" required={f.kind === "azure_openai" || f.kind === "openai_compatible"} optional={!(f.kind === "azure_openai" || f.kind === "openai_compatible")}
                   hint={k.base_url ? `Par défaut : ${k.base_url}` : "Ex. : https://mon-ressource.openai.azure.com"}>
              <Input icon={Link2} value={f.base_url ?? ""} onChange={(e) => setF({ ...f, base_url: e.target.value })} placeholder={k.base_url ?? "https://"} /></Field>
            {f.kind === "azure_openai" && <Field label="Version d'API" optional><Input value={f.api_version ?? ""} onChange={(e) => setF({ ...f, api_version: e.target.value })} placeholder="2024-10-21" /></Field>}
            <Field label="Clé d'API" required={k.needs_key && !f.has_secret} optional={!k.needs_key}
                   hint={f.has_secret ? `Clé enregistrée (${f.secret_hint ?? "••••"}) — laissez vide pour la conserver.` : undefined}>
              <Input icon={KeyRound} type="password" autoComplete="off" value={secret} onChange={(e) => setSecret(e.target.value)} placeholder={f.has_secret ? "••••••••" : "Collez la clé ici"} /></Field>
          </div>
        </FormSection>
        <FormSection title="Modèles" icon={Layers}>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Modèle de génération" optional><Input value={f.chat_model ?? ""} onChange={(e) => setF({ ...f, chat_model: e.target.value })} placeholder={k.chat_example} /></Field>
            <Field label="Modèle d'embeddings" optional hint={k.embeddings ? undefined : `${k.name} ne propose pas d'embeddings.`}>
              <Input disabled={!k.embeddings} value={f.embedding_model ?? ""} onChange={(e) => setF({ ...f, embedding_model: e.target.value })} placeholder={k.embedding_example ?? ""} /></Field>
            <Field label="Prix entrée (USD / 1 000 tokens)" optional><Input type="number" step={0.0001} min={0} value={f.input_price ?? ""} onChange={(e) => setF({ ...f, input_price: e.target.value ? Number(e.target.value) : null })} /></Field>
            <Field label="Prix sortie (USD / 1 000 tokens)" optional><Input type="number" step={0.0001} min={0} value={f.output_price ?? ""} onChange={(e) => setF({ ...f, output_price: e.target.value ? Number(e.target.value) : null })} /></Field>
          </div>
          <label className="flex items-center justify-between rounded-xl border border-border/80 p-3 text-sm"><span className="font-medium">Fournisseur activé</span><Switch checked={f.enabled ?? true} onChange={(v) => setF({ ...f, enabled: v })} label="Fournisseur activé" /></label>
        </FormSection>
      </div>
    </Dialog>
  );
}
