/** Pilote → OpenRouter: platform AI gateway — keys, model catalogue, paid models for all organisations, router
 *  health, token optimisation, budgets, usage. */
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, ArrowDown, ArrowUp, CheckCircle2, Coins, Gauge, KeyRound, Library, Plus, RefreshCw, Route, Search, Snowflake, Sparkles, Trash2, Wand2, XCircle } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { t } from "@/i18n";
import { cn, formatDateTime, timeAgo } from "@/utils/format";
import { Badge, Button, Card, CardHeader, Field, Input, PageHeader, Select, StatCard, Switch, Tabs } from "@/components/ui/primitives";
import { confirm } from "@/components/ui/confirm";

interface KeyRow {
  id: string; label: string; hint: string; source: "pilot" | "env";
  status?: { ok: boolean; error?: string; usage?: number; limit?: number | null; is_free_tier?: boolean; checked_at?: string } | null;
}
interface FreeModel { id: string; name: string; context_length: number; json: boolean; score: number }
type Role = "interactive" | "processing" | "long_context";
interface PaidModel { id: string; label: string; enabled: boolean; roles: Role[]; priority: number; max_output: number | null }
interface CatalogModel {
  id: string; name: string; vendor: string; free: boolean; context_length: number; max_output: number | null;
  input_per_mtok: number | null; output_per_mtok: number | null; json: boolean; tools: boolean;
}
interface Health { id: string; ok: number; fail: number; success_rate: number | null; latency_ms: number | null; cooling: boolean; cooldown_until: string | null; last_error: string | null; last_ok_at: string | null }
interface PoolProvider {
  code: string; label: string; signup: string; note: string; enabled: boolean; has_key: boolean; hint: string | null;
  ok: boolean | null; error: string | null; models: string[]; models_count: number; checked_at: string | null;
}
interface Optimize { compact: boolean; cache: boolean; cache_ttl_hours: number; feature_caps: Record<string, number> }
interface Savings { cache_hits: number; cache_tokens: number; compact_tokens: number; rerouted: number; truncation_avoided: number; truncated: number; tokens_saved: number }
interface Cfg {
  enabled: boolean; mode: "default" | "everywhere"; free_mode: "auto" | "manual"; free_pinned: string[]; max_fallbacks: number;
  paid_model: string | null; paid_fallbacks: string[]; interactive_tier: "paid" | "free"; scan_interval_minutes: number;
  key_check_hours: number; max_output_tokens: { free: number; paid: number }; context_ratio: number;
  paid_daily_tokens_per_tenant: number; keys: KeyRow[]; next_scan_at?: string | null; paid_models: PaidModel[]; optimize: Optimize;
  paid_models_view?: (PaidModel & { catalog: Partial<CatalogModel> | null })[];
  catalog_info?: { updated_at: string | null; count: number }; health?: Health[]; profiles?: Record<string, string[]>;
  profile_labels?: Record<string, string>; free_pool?: { providers: PoolProvider[]; usable: string[]; checked_at: string | null }; feature_caps_default?: Record<string, number>; savings?: Savings;
  state: { models_checked_at?: string; keys_checked_at?: string; models_error?: string | null; free_models?: FreeModel[]; free_count?: number; models_total?: number };
  usage?: { days: number; tiers: Record<"free" | "paid", { requests: number; errors: number; tokens: number }> };
}

const fmt = (n: number) => new Intl.NumberFormat().format(n);
const usd = (n: number | null | undefined) => (n == null ? "—" : `${n < 1 ? n.toFixed(2) : n.toFixed(n < 10 ? 2 : 0)} $`);
const ROLE_LABELS: Record<Role, string> = { interactive: "Assistants", processing: "Secours des traitements", long_context: "Longs documents" };
const FEATURE_LABELS: Record<string, string> = {
  classification: "Classement", metadata_extraction: "Extraction des métadonnées", document_splitting: "Découpage",
  document_summary: "Résumé", connection_test: "Test de connexion", prompt_test: "Test de prompt",
};

export default function PilotOpenRouterPage() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["platform", "openrouter"], queryFn: () => api<Cfg>("/platform/openrouter") });
  const [f, setF] = useState<Cfg | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  useEffect(() => { if (q.data) setF(q.data); }, [q.data]);
  if (!f) return <PageHeader title={t("OpenRouter")} />;

  const reload = () => qc.invalidateQueries({ queryKey: ["platform", "openrouter"] });
  const run = async (name: string, fn: () => Promise<unknown>, ok: string) => {
    setBusy(name);
    try { await fn(); toast.success(ok); reload(); } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  const save = () => run("save", () => api("/platform/openrouter", { method: "PUT", body: {
    enabled: f.enabled, mode: f.mode, free_mode: f.free_mode, free_pinned: f.free_pinned, max_fallbacks: f.max_fallbacks,
    paid_models: f.paid_models.map((m, i) => ({ ...m, priority: i + 1 })), optimize: f.optimize, interactive_tier: f.interactive_tier,
    scan_interval_minutes: f.scan_interval_minutes, key_check_hours: f.key_check_hours, max_output_tokens: f.max_output_tokens,
    context_ratio: f.context_ratio, paid_daily_tokens_per_tenant: f.paid_daily_tokens_per_tenant,
  } }), t("Réglages enregistrés"));
  const models = f.state.free_models ?? [];
  const okKeys = f.keys.filter((k) => k.status?.ok).length;
  const tiers = f.usage?.tiers;
  const togglePin = (id: string) => setF({ ...f, free_pinned: f.free_pinned.includes(id) ? f.free_pinned.filter((x) => x !== id) : [...f.free_pinned, id].slice(0, 10) });
  const setPaid = (paid_models: PaidModel[]) => setF({ ...f, paid_models });
  const addPaid = (m: CatalogModel) => {
    if (f.paid_models.some((x) => x.id === m.id)) return toast.info(t("Déjà dans la liste"));
    setPaid([...f.paid_models, { id: m.id, label: m.name, enabled: true, roles: ["interactive"], priority: f.paid_models.length + 1, max_output: null }]);
    toast.success(t("Ajouté : pensez à enregistrer"));
  };
  const catalogOf = (id: string) => f.paid_models_view?.find((x) => x.id === id)?.catalog ?? null;
  const sv = f.savings;

  return (
    <div className="space-y-6 pb-24">
      <PageHeader title={t("Fournisseurs d'IA")} description={t("IA par défaut de toute la plateforme : OpenRouter et des fournisseurs gratuits (Groq, Gemini, Cerebras, Mistral, GitHub Models), modèles payants facultatifs, bascule automatique entre modèles, fournisseurs et clés.")}
                  actions={<Button variant="outline" onClick={() => run("refresh", () => api("/platform/openrouter/refresh", { method: "POST" }), t("Catalogue et modèles renouvelés"))} loading={busy === "refresh"}>
                    <RefreshCw className="size-4" /> {t("Exécuter maintenant")}</Button>} />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label={t("Clés valides")} value={`${okKeys} / ${f.keys.length}`} icon={KeyRound} tone={okKeys ? "emerald" : "rose"}
                  hint={f.state.keys_checked_at ? `${t("vérifiées")} ${timeAgo(f.state.keys_checked_at)}` : t("jamais vérifiées")} />
        <StatCard label={t("Modèles gratuits")} value={String(f.state.free_count ?? 0)} icon={Sparkles}
                  hint={f.state.models_checked_at ? `${t("scan")} ${timeAgo(f.state.models_checked_at)}` : t("aucun scan")} />
        <StatCard label={t("Tokens gratuits (30 j)")} value={fmt(tiers?.free.tokens ?? 0)} icon={Gauge} hint={`${fmt(tiers?.free.requests ?? 0)} ${t("requêtes")}`} />
        <StatCard label={t("Tokens payants (30 j)")} value={fmt(tiers?.paid.tokens ?? 0)} icon={Coins} hint={`${fmt(tiers?.paid.requests ?? 0)} ${t("requêtes")}`} />
      </div>

      {!f.keys.length && !(f.free_pool?.usable.length) && (
        <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-sm text-amber-900 dark:text-amber-100">
          {t("Aucune clé : les organisations sans fournisseur d'IA n'ont pas d'IA. Chaque fournisseur ci-dessous a une offre gratuite sans carte bancaire : créez la clé sur son site (lien « Créer une clé gratuite »), collez-la ici, et le planificateur choisit les meilleurs modèles. Trois fournisseurs ou plus assurent la continuité pendant vos démonstrations.")}
        </div>
      )}

      <OpenRouterKeysCard keys={f.keys} onChange={reload} />

      {f.free_pool && <FreePoolCard pool={f.free_pool} onChange={reload} />}

      <Card>
        <CardHeader icon={Route} title={t("Routage")} description={t("Traitements des documents (classement, extraction, découpage, résumés) : modèles gratuits. Assistants (Lina, Victor, agents) : modèle payant s'il est renseigné, sinon gratuit.")} />
        <div className="grid gap-4 px-5 pb-5 md:grid-cols-2">
          <Field label={t("Activer OpenRouter")}><Switch checked={f.enabled} onChange={(v) => setF({ ...f, enabled: v })} label={t("Activer OpenRouter")} /></Field>
          <Field label={t("Organisations concernées")}>
            <Select value={f.mode} onChange={(e) => setF({ ...f, mode: e.target.value as Cfg["mode"] })}>
              <option value="default">{t("Celles sans fournisseur d'IA propre")}</option>
              <option value="everywhere">{t("Toutes (OpenRouter en priorité)")}</option>
            </Select>
          </Field>
          <Field label={t("Assistants")}>
            <Select value={f.interactive_tier} onChange={(e) => setF({ ...f, interactive_tier: e.target.value as "paid" | "free" })}>
              <option value="paid">{t("Modèle payant (secours gratuit)")}</option>
              <option value="free">{t("Modèles gratuits")}</option>
            </Select>
          </Field>
          <Field label={t("Modèles par requête")} hint={t("OpenRouter essaie ces modèles dans l'ordre si le premier est saturé ou indisponible.")}>
            <Input type="number" min={1} max={5} value={f.max_fallbacks} onChange={(e) => setF({ ...f, max_fallbacks: Number(e.target.value) })} />
          </Field>
        </div>
      </Card>

      <PaidModelsCard models={f.paid_models} setModels={setPaid} catalogOf={catalogOf} />

      <Card>
        <CardHeader icon={Activity} title={t("Routeur et santé des modèles")}
                    description={t("Chaque réponse et chaque échec mettent à jour la fiabilité et la latence du modèle. Un modèle limité en débit ou en échec 3 fois de suite est mis en pause (2 min, puis 4, 8… jusqu'à 1 h) et le routeur bascule sur le suivant.")} />
        <div className="grid gap-3 border-t border-border/60 px-5 py-4 md:grid-cols-3">
          {Object.entries(f.profiles ?? {}).map(([p, chain]) => (
            <div key={p} className="rounded-lg border border-border/60 p-3">
              <p className="text-sm font-medium">{f.profile_labels?.[p] ?? p}</p>
              <ol className="mt-2 space-y-1 text-xs">
                {chain.map((m, i) => <li key={m} className="flex gap-2"><span className="w-4 text-right tabular-nums text-muted-foreground">{i + 1}</span><span className="truncate font-mono">{m}</span></li>)}
              </ol>
            </div>
          ))}
        </div>
        <div className="max-h-[360px] overflow-auto border-t border-border/60">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-card text-left text-xs text-muted-foreground">
              <tr><th className="px-5 py-2 font-medium">{t("Modèle")}</th><th className="px-3 py-2 text-right font-medium">{t("Réussite")}</th>
                <th className="px-3 py-2 text-right font-medium">{t("Appels")}</th><th className="px-3 py-2 text-right font-medium">{t("Latence")}</th>
                <th className="px-5 py-2 font-medium">{t("État")}</th></tr>
            </thead>
            <tbody className="divide-y divide-border/60">
              {(f.health ?? []).filter((h) => h.ok + h.fail > 0).length === 0 && (
                <tr><td colSpan={5} className="px-5 py-4 text-muted-foreground">{t("Aucun appel mesuré pour l'instant : la santé se remplit au fil des requêtes.")}</td></tr>)}
              {(f.health ?? []).filter((h) => h.ok + h.fail > 0).map((h) => (
                <tr key={h.id}>
                  <td className="max-w-[340px] truncate px-5 py-2 font-mono text-xs">{h.id}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{h.success_rate == null ? "—" : `${Math.round(h.success_rate * 100)} %`}</td>
                  <td className="px-3 py-2 text-right tabular-nums text-muted-foreground">{fmt(h.ok + h.fail)}</td>
                  <td className="px-3 py-2 text-right tabular-nums text-muted-foreground">{h.latency_ms ? `${(h.latency_ms / 1000).toFixed(1)} s` : "—"}</td>
                  <td className="px-5 py-2">
                    {h.cooling
                      ? <Badge tone="amber" title={h.last_error ?? ""}><Snowflake className="size-3" /> {t("En pause jusqu'à")} {h.cooldown_until ? formatDateTime(h.cooldown_until) : ""}</Badge>
                      : h.fail && !h.ok ? <Badge tone="red" title={h.last_error ?? ""}>{t("Échecs")}</Badge> : <Badge tone="green">{t("Disponible")}</Badge>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card>
        <CardHeader icon={Wand2} title={t("Optimisation des tokens")}
                    description={t("Le texte est compacté avant l'envoi (espaces, points de conduite, en-têtes et pieds de page répétés sur chaque page), la longueur des réponses est plafonnée par traitement, et une même demande sur un même texte est servie depuis le cache de l'organisation.")} />
        <div className="grid gap-4 border-t border-border/60 px-5 py-4 sm:grid-cols-2 xl:grid-cols-4">
          <StatCard label={t("Tokens économisés (30 j)")} value={fmt(sv?.tokens_saved ?? 0)} icon={Wand2} tone="emerald" hint={`${fmt(sv?.compact_tokens ?? 0)} ${t("par compaction")}`} />
          <StatCard label={t("Réponses servies par le cache")} value={fmt(sv?.cache_hits ?? 0)} icon={Library} hint={`${fmt(sv?.cache_tokens ?? 0)} ${t("tokens non consommés")}`} />
          <StatCard label={t("Bascules du routeur")} value={fmt(sv?.rerouted ?? 0)} icon={Route} hint={`${fmt(sv?.truncation_avoided ?? 0)} ${t("textes longs envoyés à un grand modèle")}`} />
          <StatCard label={t("Textes raccourcis")} value={fmt(sv?.truncated ?? 0)} icon={Gauge} tone={sv?.truncated ? "amber" : "blue"} hint={t("faute de modèle assez grand")} />
        </div>
        <div className="grid gap-4 px-5 pb-5 md:grid-cols-3">
          <Field label={t("Compacter le texte envoyé")}><Switch checked={f.optimize.compact} onChange={(v) => setF({ ...f, optimize: { ...f.optimize, compact: v } })} label={t("Compacter le texte envoyé")} /></Field>
          <Field label={t("Cache des réponses")} hint={t("Classement, extraction, découpage, résumé, traduction ; propre à chaque organisation.")}>
            <Switch checked={f.optimize.cache} onChange={(v) => setF({ ...f, optimize: { ...f.optimize, cache: v } })} label={t("Cache des réponses")} />
          </Field>
          <Field label={t("Durée du cache")}><Input type="number" suffix="h" min={1} max={720} value={f.optimize.cache_ttl_hours} onChange={(e) => setF({ ...f, optimize: { ...f.optimize, cache_ttl_hours: Number(e.target.value) } })} /></Field>
        </div>
        <div className="grid gap-4 border-t border-border/60 px-5 py-4 sm:grid-cols-2 xl:grid-cols-3">
          {Object.entries(f.feature_caps_default ?? {}).map(([k, def]) => (
            <Field key={k} label={`${t("Réponse max")} · ${t(FEATURE_LABELS[k] ?? k)}`}>
              <Input type="number" suffix="tokens" min={50} placeholder={String(def)} value={f.optimize.feature_caps[k] ?? ""}
                     onChange={(e) => { const caps = { ...f.optimize.feature_caps }; if (e.target.value) caps[k] = Number(e.target.value); else delete caps[k]; setF({ ...f, optimize: { ...f.optimize, feature_caps: caps } }); }} />
            </Field>
          ))}
        </div>
      </Card>

      <CatalogCard onAdd={addPaid} info={f.catalog_info} />

      <Card>
        <CardHeader icon={Gauge} title={t("Tokens, mémoire et utilisation")} description={t("Le texte envoyé est raccourci au milieu pour tenir dans la fenêtre du modèle ; une fois le budget payant du jour épuisé, l'organisation passe sur les modèles gratuits.")} />
        <div className="grid gap-4 px-5 pb-5 sm:grid-cols-2 xl:grid-cols-4">
          <Field label={t("Réponse max · gratuit")}><Input type="number" suffix="tokens" value={f.max_output_tokens.free} onChange={(e) => setF({ ...f, max_output_tokens: { ...f.max_output_tokens, free: Number(e.target.value) } })} /></Field>
          <Field label={t("Réponse max · payant")}><Input type="number" suffix="tokens" value={f.max_output_tokens.paid} onChange={(e) => setF({ ...f, max_output_tokens: { ...f.max_output_tokens, paid: Number(e.target.value) } })} /></Field>
          <Field label={t("Part de la fenêtre pour le texte")}><Input type="number" step={0.05} min={0.3} max={0.95} value={f.context_ratio} onChange={(e) => setF({ ...f, context_ratio: Number(e.target.value) })} /></Field>
          <Field label={t("Budget payant / organisation / jour")}><Input type="number" suffix="tokens" value={f.paid_daily_tokens_per_tenant} onChange={(e) => setF({ ...f, paid_daily_tokens_per_tenant: Number(e.target.value) })} /></Field>
          <Field label={t("Renouvellement automatique du catalogue")} hint={f.next_scan_at ? `${t("Prochaine exécution")} : ${formatDateTime(f.next_scan_at)}` : t("Par défaut toutes les 15 min ; « Exécuter maintenant » force le renouvellement.")}>
            <Input type="number" suffix="min" min={5} max={1440} value={f.scan_interval_minutes} onChange={(e) => setF({ ...f, scan_interval_minutes: Number(e.target.value) })} />
          </Field>
          <Field label={t("Vérification des clés")} hint={t("Et à chaque ouverture du site par un utilisateur connecté, si elle date de plus longtemps.")}><Input type="number" suffix="h" min={1} value={f.key_check_hours} onChange={(e) => setF({ ...f, key_check_hours: Number(e.target.value) })} /></Field>
        </div>
      </Card>

      <Card>
        <CardHeader icon={Sparkles} title={t("Modèles gratuits détectés")}
                    description={f.state.models_error ? `${t("Dernier scan en échec")} : ${f.state.models_error}` : t("Classés par fiabilité (taille de contexte, sortie JSON, familles reconnues). En mode manuel, cochez ceux à utiliser en premier.")}
                    actions={<Select value={f.free_mode} onChange={(e) => setF({ ...f, free_mode: e.target.value as "auto" | "manual" })} className="w-40">
                      <option value="auto">{t("Automatique")}</option><option value="manual">{t("Manuel")}</option></Select>} />
        <div className="max-h-[420px] divide-y divide-border/60 overflow-y-auto border-t border-border/60">
          {models.length === 0 && <p className="px-5 py-4 text-sm text-muted-foreground">{t("Aucun scan pour l'instant : ajoutez une clé ou lancez « Scanner maintenant ».")}</p>}
          {models.map((m, i) => (
            <label key={m.id} className={cn("flex items-center gap-3 px-5 py-2.5 text-sm", f.free_mode === "manual" && "cursor-pointer hover:bg-muted/40")}>
              {f.free_mode === "manual"
                ? <input type="checkbox" className="size-4 accent-[hsl(var(--primary))]" checked={f.free_pinned.includes(m.id)} onChange={() => togglePin(m.id)} />
                : <span className="w-5 text-right text-xs tabular-nums text-muted-foreground">{i + 1}</span>}
              <span className="min-w-0 flex-1 truncate"><span className="font-medium">{m.name}</span> <span className="font-mono text-xs text-muted-foreground">{m.id}</span></span>
              {m.json && <Badge tone="green">JSON</Badge>}
              <span className="w-24 text-right text-xs tabular-nums text-muted-foreground">{fmt(m.context_length)} tok</span>
            </label>
          ))}
        </div>
        {f.state.models_checked_at && <p className="border-t border-border/60 px-5 py-2 text-xs text-muted-foreground">{t("Dernier scan")} : {formatDateTime(f.state.models_checked_at)} · {f.state.models_total ?? 0} {t("modèles au catalogue")}</p>}
      </Card>

      <div className="fixed inset-x-0 bottom-0 z-30 border-t border-border/70 bg-card/90 backdrop-blur md:left-64">
        <div className="mx-auto flex max-w-[1400px] items-center justify-end gap-2 py-3 pl-4 pr-4 sm:pr-48 md:pl-8">
          <Button variant="ghost" onClick={() => q.data && setF(q.data)}>{t("Annuler")}</Button>
          <Button onClick={save} loading={busy === "save"}>{t("Enregistrer")}</Button>
        </div>
      </div>
    </div>
  );
}


function PaidModelsCard({ models, setModels, catalogOf }: {
  models: PaidModel[]; setModels: (m: PaidModel[]) => void; catalogOf: (id: string) => Partial<CatalogModel> | null;
}) {
  const update = (i: number, patch: Partial<PaidModel>) => setModels(models.map((m, j) => (j === i ? { ...m, ...patch } : m)));
  const move = (i: number, d: -1 | 1) => {
    const j = i + d;
    if (j < 0 || j >= models.length) return;
    const next = [...models];
    [next[i], next[j]] = [next[j], next[i]];
    setModels(next);
  };
  const toggleRole = (i: number, r: Role) => {
    const roles = models[i].roles.includes(r) ? models[i].roles.filter((x) => x !== r) : [...models[i].roles, r];
    if (roles.length) update(i, { roles });
  };
  return (
    <Card>
      <CardHeader icon={Coins} title={t("Modèles payants (toutes les organisations)")}
                  description={t("Ajoutez-les depuis le catalogue ci-dessous. Assistants : Lina, Victor, agents. Secours des traitements : dernier recours quand les modèles gratuits échouent. Longs documents : utilisé quand aucun modèle gratuit n'a une fenêtre assez grande. Les prix viennent du catalogue et alimentent la grille de facturation ; le budget quotidien par organisation s'applique.")} />
      <div className="divide-y divide-border/60 border-t border-border/60">
        {models.length === 0 && <p className="px-5 py-4 text-sm text-muted-foreground">{t("Aucun modèle payant : tout passe par les modèles gratuits.")}</p>}
        {models.map((m, i) => {
          const c = catalogOf(m.id);
          return (
            <div key={m.id} className="grid gap-3 px-5 py-3 text-sm lg:grid-cols-[auto_1fr_auto_auto] lg:items-center">
              <div className="flex items-center gap-1">
                <span className="w-5 text-right text-xs tabular-nums text-muted-foreground">{i + 1}</span>
                <Button size="sm" variant="ghost" aria-label={t("Monter")} onClick={() => move(i, -1)} disabled={i === 0}><ArrowUp className="size-3.5" /></Button>
                <Button size="sm" variant="ghost" aria-label={t("Descendre")} onClick={() => move(i, 1)} disabled={i === models.length - 1}><ArrowDown className="size-3.5" /></Button>
              </div>
              <div className="min-w-0">
                <p className="truncate"><span className="font-medium">{m.label || c?.name || m.id}</span> <span className="font-mono text-xs text-muted-foreground">{m.id}</span></p>
                <p className="mt-0.5 text-xs text-muted-foreground">
                  {c ? <>{usd(c.input_per_mtok)} / {usd(c.output_per_mtok)} {t("par million de tokens (entrée / sortie)")} · {fmt(c.context_length ?? 0)} tok</> : <span className="text-amber-700 dark:text-amber-300">{t("Prix inconnus : le prochain scan les complétera")}</span>}
                </p>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {(Object.keys(ROLE_LABELS) as Role[]).map((r) => (
                    <button key={r} type="button" onClick={() => toggleRole(i, r)}
                            className={cn("rounded-full px-2.5 py-0.5 text-xs ring-1 ring-inset transition", m.roles.includes(r) ? "bg-primary/10 text-primary ring-primary/30" : "text-muted-foreground ring-border hover:bg-muted")}>
                      {t(ROLE_LABELS[r])}
                    </button>
                  ))}
                </div>
              </div>
              <Input className="w-36" type="number" min={128} suffix="tok" placeholder={t("Réponse max")} aria-label={t("Réponse max")}
                     value={m.max_output ?? ""} onChange={(e) => update(i, { max_output: e.target.value ? Number(e.target.value) : null })} />
              <div className="flex items-center gap-2">
                <Switch checked={m.enabled} onChange={(v) => update(i, { enabled: v })} label={t("Actif")} />
                <Button size="sm" variant="ghost" aria-label={t("Retirer")} onClick={() => setModels(models.filter((_, j) => j !== i))}><Trash2 className="size-4" /></Button>
              </div>
            </div>
          );
        })}
      </div>
    </Card>
  );
}

function CatalogCard({ onAdd, info }: { onAdd: (m: CatalogModel) => void; info?: { updated_at: string | null; count: number } }) {
  const [tier, setTier] = useState<"paid" | "free">("paid");
  const [search, setSearch] = useState("");
  const q = useQuery({
    queryKey: ["platform", "openrouter", "catalog", tier, search],
    queryFn: () => api<{ total: number; models: CatalogModel[] }>(`/platform/openrouter/catalog?tier=${tier}&limit=80&q=${encodeURIComponent(search)}`),
  });
  return (
    <Card>
      <CardHeader icon={Library} title={t("Catalogue des modèles")}
                  description={`${t("Rempli automatiquement par le planificateur à chaque scan : fenêtre, réponse max, prix, sortie JSON, outils.")} ${info?.updated_at ? `${t("Mis à jour")} ${timeAgo(info.updated_at)} · ${fmt(info.count)} ${t("modèles")}` : t("Pas encore de scan.")}`}
                  actions={<Tabs value={tier} onChange={setTier} items={[{ value: "paid", label: t("Payants") }, { value: "free", label: t("Gratuits") }]} />} />
      <div className="border-t border-border/60 px-5 py-3">
        <Input icon={Search} placeholder={t("Rechercher un modèle (nom, éditeur, identifiant)")} value={search} onChange={(e) => setSearch(e.target.value)} aria-label={t("Rechercher un modèle")} />
      </div>
      <div className="max-h-[440px] overflow-auto border-t border-border/60">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-card text-left text-xs text-muted-foreground">
            <tr><th className="px-5 py-2 font-medium">{t("Modèle")}</th><th className="px-3 py-2 text-right font-medium">{t("Fenêtre")}</th>
              {tier === "paid" && <><th className="px-3 py-2 text-right font-medium">{t("Entrée / M")}</th><th className="px-3 py-2 text-right font-medium">{t("Sortie / M")}</th></>}
              <th className="px-3 py-2 font-medium">{t("Capacités")}</th>{tier === "paid" && <th className="px-5 py-2" />}</tr>
          </thead>
          <tbody className="divide-y divide-border/60">
            {(q.data?.models ?? []).map((m) => (
              <tr key={m.id}>
                <td className="max-w-[360px] px-5 py-2"><p className="truncate font-medium">{m.name}</p><p className="truncate font-mono text-xs text-muted-foreground">{m.id}</p></td>
                <td className="px-3 py-2 text-right tabular-nums text-muted-foreground">{fmt(m.context_length)}</td>
                {tier === "paid" && <><td className="px-3 py-2 text-right tabular-nums">{usd(m.input_per_mtok)}</td><td className="px-3 py-2 text-right tabular-nums">{usd(m.output_per_mtok)}</td></>}
                <td className="px-3 py-2"><div className="flex gap-1">{m.json && <Badge tone="green">JSON</Badge>}{m.tools && <Badge tone="blue">{t("Outils")}</Badge>}</div></td>
                {tier === "paid" && <td className="px-5 py-2 text-right"><Button size="sm" variant="outline" onClick={() => onAdd(m)}><Plus className="size-3.5" /> {t("Ajouter")}</Button></td>}
              </tr>
            ))}
            {q.data && q.data.models.length === 0 && <tr><td colSpan={6} className="px-5 py-4 text-muted-foreground">{t("Aucun modèle ne correspond.")}</td></tr>}
          </tbody>
        </table>
      </div>
      {q.data && <p className="border-t border-border/60 px-5 py-2 text-xs text-muted-foreground">{fmt(q.data.total)} {t("modèles")}{q.data.total > q.data.models.length ? ` · ${t("affinez la recherche pour voir les autres")}` : ""}</p>}
    </Card>
  );
}


function FreePoolCard({ pool, onChange }: { pool: { providers: PoolProvider[]; usable: string[]; checked_at: string | null }; onChange: () => void }) {
  const [keys, setKeys] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const put = async (code: string, body: Record<string, unknown>, ok: string) => {
    setBusy(code);
    try { await api(`/platform/ai-pool/${code}`, { method: "PUT", body }); toast.success(ok); setKeys((k) => ({ ...k, [code]: "" })); onChange(); }
    catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  const move = async (i: number, d: -1 | 1) => {
    const order = pool.providers.map((p) => p.code);
    const j = i + d;
    if (j < 0 || j >= order.length) return;
    [order[i], order[j]] = [order[j], order[i]];
    try { await api("/platform/ai-pool", { method: "PUT", body: { order } }); onChange(); } catch (e) { toast.error((e as Error).message); }
  };
  return (
    <Card>
      <CardHeader icon={Sparkles} title={t("Fournisseurs gratuits de la plateforme")}
                  description={`${t("Utilisés derrière OpenRouter, ou à sa place sans clé OpenRouter, dans cet ordre ; un fournisseur saturé passe la main au suivant. Le planificateur vérifie les clés et choisit les modèles toutes les 15 min.")} ${pool.usable.length} ${t("actif(s)")}${pool.checked_at ? ` · ${t("vérifiés")} ${timeAgo(pool.checked_at)}` : ""}`} />
      <div className="divide-y divide-border/60 border-t border-border/60">
        {pool.providers.map((p, i) => (
          <div key={p.code} className="grid gap-3 px-5 py-4 text-sm lg:grid-cols-[auto_1fr_minmax(260px,360px)] lg:items-start">
            <div className="flex items-center gap-1">
              <span className="w-5 text-right text-xs tabular-nums text-muted-foreground">{i + 1}</span>
              <Button size="sm" variant="ghost" aria-label={t("Monter")} onClick={() => move(i, -1)} disabled={i === 0}><ArrowUp className="size-3.5" /></Button>
              <Button size="sm" variant="ghost" aria-label={t("Descendre")} onClick={() => move(i, 1)} disabled={i === pool.providers.length - 1}><ArrowDown className="size-3.5" /></Button>
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{p.label}</span>
                {p.has_key ? (p.ok ? <Badge tone="green"><CheckCircle2 className="size-3" /> {t("Actif")}</Badge> : <Badge tone="red"><XCircle className="size-3" /> {p.error ?? t("Clé refusée")}</Badge>) : <Badge>{t("Sans clé")}</Badge>}
                {p.has_key && !p.enabled && <Badge tone="amber">{t("Désactivé")}</Badge>}
                <a href={p.signup} target="_blank" rel="noreferrer" className="text-xs text-primary underline-offset-2 hover:underline">{t("Créer une clé gratuite")}</a>
              </div>
              <p className="mt-1 text-xs text-muted-foreground">{t(p.note)}</p>
              {p.models.length > 0 && <p className="mt-1.5 truncate font-mono text-xs">{p.models.join(" · ")} <span className="font-sans text-muted-foreground">({p.models_count} {t("modèles")})</span></p>}
            </div>
            <div className="space-y-2">
              <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (keys[p.code]) put(p.code, { key: keys[p.code] }, t("Clé enregistrée et vérifiée")); }}>
                <Input type="password" autoComplete="off" placeholder={p.has_key ? `${t("Remplacer")} ${p.hint ?? ""}` : t("Coller la clé gratuite")} aria-label={`${t("Clé")} ${p.label}`}
                       value={keys[p.code] ?? ""} onChange={(e) => setKeys({ ...keys, [p.code]: e.target.value })} />
                <Button type="submit" size="sm" disabled={!keys[p.code] || (keys[p.code] ?? "").length < 10} loading={busy === p.code}>{t("Enregistrer")}</Button>
              </form>
              {p.has_key && (
                <div className="flex items-center gap-3">
                  <Switch checked={p.enabled} onChange={(v) => put(p.code, { enabled: v }, v ? t("Fournisseur activé") : t("Fournisseur désactivé"))} label={t("Actif")} />
                  <Button size="sm" variant="ghost" onClick={async () => { if (await confirm(t("Retirer la clé de ce fournisseur ?"))) put(p.code, { remove_key: true }, t("Clé retirée")); }}>
                    <Trash2 className="size-4" /> {t("Retirer la clé")}</Button>
                </div>)}
            </div>
          </div>
        ))}
      </div>
    </Card>
  );
}


function OpenRouterKeysCard({ keys, onChange }: { keys: KeyRow[]; onChange: () => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [newKey, setNewKey] = useState({ key: "", label: "" });
  const [edit, setEdit] = useState<{ id: string; key: string; label: string } | null>(null);
  const run = async (id: string, fn: () => Promise<unknown>, ok: string) => {
    setBusy(id);
    try { await fn(); toast.success(ok); onChange(); return true; } catch (e) { toast.error((e as Error).message); return false; } finally { setBusy(null); }
  };
  const valid = (k: string) => k.trim().startsWith("sk-or-") && k.trim().length >= 20;
  return (
    <Card id="cles-openrouter">
      <CardHeader icon={KeyRound} title={t("Clés OpenRouter")}
                  description={t("Collez ici la clé créée sur openrouter.ai (page Keys) : elle est chiffrée, vérifiée tout de suite et jamais réaffichée. Plusieurs clés sont essayées dans l'ordre ; « Remplacer » met à jour une clé sans changer sa place.")}
                  actions={<a href="https://openrouter.ai/settings/keys" target="_blank" rel="noreferrer" className="text-sm text-primary underline-offset-2 hover:underline">{t("Créer une clé gratuite")}</a>} />
      <div className="divide-y divide-border/60 border-t border-border/60">
        {keys.length === 0 && <p className="px-5 py-3 text-sm text-muted-foreground">{t("Aucune clé OpenRouter pour l'instant.")}</p>}
        {keys.map((k) => (
          <div key={k.id} className="px-5 py-3 text-sm">
            <div className="flex flex-wrap items-center gap-3">
              {k.status?.ok ? <CheckCircle2 className="size-4 text-emerald-600" /> : k.status ? <XCircle className="size-4 text-red-600" /> : <KeyRound className="size-4 text-muted-foreground" />}
              <span className="font-mono text-xs">{k.hint}</span>
              <span className="truncate">{k.label || t("Sans libellé")}</span>
              {k.source === "env" && <Badge tone="neutral">{t("Serveur")}</Badge>}
              {k.status?.is_free_tier && <Badge tone="blue">{t("Offre gratuite")}</Badge>}
              {k.status?.ok ? <Badge tone="green">{t("Valide")}</Badge> : k.status ? <Badge tone="red">{k.status.error ?? t("Refusée")}</Badge> : null}
              <span className="ml-auto text-xs text-muted-foreground">
                {k.status?.usage != null ? `${t("consommé")} ${k.status.usage}${k.status.limit != null ? ` / ${k.status.limit}` : ""} $` : ""}
              </span>
              {k.source === "pilot" && <>
                <Button size="sm" variant="outline" onClick={() => setEdit(edit?.id === k.id ? null : { id: k.id, key: "", label: k.label ?? "" })}>{t("Remplacer")}</Button>
                <Button size="sm" variant="ghost" aria-label={t("Supprimer la clé")} onClick={async () => {
                  if (await confirm(t("Supprimer cette clé ?"))) run(k.id, () => api(`/platform/openrouter/keys/${k.id}`, { method: "DELETE" }), t("Clé supprimée"));
                }}><Trash2 className="size-4" /></Button></>}
            </div>
            {edit?.id === k.id && (
              <form className="mt-3 grid gap-3 sm:grid-cols-[1fr_200px_auto]" onSubmit={async (e) => {
                e.preventDefault();
                const body: Record<string, string> = { label: edit.label };
                if (edit.key) body.key = edit.key;
                if (await run(k.id, () => api(`/platform/openrouter/keys/${k.id}`, { method: "PUT", body }), edit.key ? t("Clé remplacée et vérifiée") : t("Libellé mis à jour"))) setEdit(null);
              }}>
                <Input type="password" autoComplete="off" placeholder={t("Nouvelle valeur (sk-or-v1-…)")} value={edit.key} onChange={(e) => setEdit({ ...edit, key: e.target.value })} aria-label={t("Nouvelle valeur de la clé")} />
                <Input placeholder={t("Libellé")} value={edit.label} onChange={(e) => setEdit({ ...edit, label: e.target.value })} aria-label={t("Libellé")} />
                <Button type="submit" loading={busy === k.id} disabled={!!edit.key && !valid(edit.key)}>{t("Enregistrer")}</Button>
                {!!edit.key && !valid(edit.key) && <p className="text-xs text-red-600 sm:col-span-3">{t("Une clé OpenRouter commence par « sk-or- » (page Keys de votre compte OpenRouter).")}</p>}
              </form>)}
          </div>
        ))}
        <form className="grid gap-3 px-5 py-4 sm:grid-cols-[1fr_200px_auto]" onSubmit={async (e) => {
          e.preventDefault();
          if (await run("add", () => api("/platform/openrouter/keys", { method: "POST", body: { key: newKey.key, label: newKey.label || null } }), t("Clé ajoutée et vérifiée"))) setNewKey({ key: "", label: "" });
        }}>
          <Input type="password" autoComplete="off" placeholder="sk-or-v1-…" value={newKey.key} onChange={(e) => setNewKey({ ...newKey, key: e.target.value })} aria-label={t("Nouvelle clé")} />
          <Input placeholder={t("Libellé (facultatif)")} value={newKey.label} onChange={(e) => setNewKey({ ...newKey, label: e.target.value })} aria-label={t("Libellé")} />
          <Button type="submit" disabled={!valid(newKey.key)} loading={busy === "add"}><Plus className="size-4" /> {t("Ajouter")}</Button>
          {newKey.key.length > 5 && !valid(newKey.key) && <p className="text-xs text-red-600 sm:col-span-3">{t("Une clé OpenRouter commence par « sk-or- » (page Keys de votre compte OpenRouter).")}</p>}
        </form>
      </div>
    </Card>
  );
}
