/** Pilote → OpenRouter: platform AI gateway — keys, free-model scan, paid model, routing, token budgets, usage. */
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Coins, Gauge, KeyRound, Plus, RefreshCw, Route, Sparkles, Trash2, XCircle } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { t } from "@/i18n";
import { cn, formatDateTime, timeAgo } from "@/utils/format";
import { Badge, Button, Card, CardHeader, Field, Input, PageHeader, Select, StatCard, Switch } from "@/components/ui/primitives";
import { confirm } from "@/components/ui/confirm";

interface KeyRow {
  id: string; label: string; hint: string; source: "pilot" | "env";
  status?: { ok: boolean; error?: string; usage?: number; limit?: number | null; is_free_tier?: boolean; checked_at?: string } | null;
}
interface FreeModel { id: string; name: string; context_length: number; json: boolean; score: number }
interface Cfg {
  enabled: boolean; mode: "default" | "everywhere"; free_mode: "auto" | "manual"; free_pinned: string[]; max_fallbacks: number;
  paid_model: string | null; paid_fallbacks: string[]; interactive_tier: "paid" | "free"; scan_interval_minutes: number;
  key_check_hours: number; max_output_tokens: { free: number; paid: number }; context_ratio: number;
  paid_daily_tokens_per_tenant: number; keys: KeyRow[];
  state: { models_checked_at?: string; keys_checked_at?: string; models_error?: string | null; free_models?: FreeModel[]; free_count?: number; models_total?: number };
  usage?: { days: number; tiers: Record<"free" | "paid", { requests: number; errors: number; tokens: number }> };
}

const fmt = (n: number) => new Intl.NumberFormat().format(n);

export default function PilotOpenRouterPage() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["platform", "openrouter"], queryFn: () => api<Cfg>("/platform/openrouter") });
  const [f, setF] = useState<Cfg | null>(null);
  const [newKey, setNewKey] = useState({ key: "", label: "" });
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
    paid_model: f.paid_model || null, paid_fallbacks: f.paid_fallbacks, interactive_tier: f.interactive_tier,
    scan_interval_minutes: f.scan_interval_minutes, key_check_hours: f.key_check_hours, max_output_tokens: f.max_output_tokens,
    context_ratio: f.context_ratio, paid_daily_tokens_per_tenant: f.paid_daily_tokens_per_tenant,
  } }), t("Réglages enregistrés"));
  const models = f.state.free_models ?? [];
  const okKeys = f.keys.filter((k) => k.status?.ok).length;
  const tiers = f.usage?.tiers;
  const togglePin = (id: string) => setF({ ...f, free_pinned: f.free_pinned.includes(id) ? f.free_pinned.filter((x) => x !== id) : [...f.free_pinned, id].slice(0, 10) });

  return (
    <div className="space-y-6 pb-24">
      <PageHeader title={t("OpenRouter")} description={t("Passerelle d'IA par défaut de toute la plateforme : modèles gratuits pour les traitements, modèle payant pour le reste, bascule automatique entre modèles et entre clés.")}
                  actions={<Button variant="outline" onClick={() => run("refresh", () => api("/platform/openrouter/refresh", { method: "POST" }), t("Scan terminé"))} loading={busy === "refresh"}>
                    <RefreshCw className="size-4" /> {t("Scanner maintenant")}</Button>} />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label={t("Clés valides")} value={`${okKeys} / ${f.keys.length}`} icon={KeyRound} tone={okKeys ? "emerald" : "rose"}
                  hint={f.state.keys_checked_at ? `${t("vérifiées")} ${timeAgo(f.state.keys_checked_at)}` : t("jamais vérifiées")} />
        <StatCard label={t("Modèles gratuits")} value={String(f.state.free_count ?? 0)} icon={Sparkles}
                  hint={f.state.models_checked_at ? `${t("scan")} ${timeAgo(f.state.models_checked_at)}` : t("aucun scan")} />
        <StatCard label={t("Tokens gratuits (30 j)")} value={fmt(tiers?.free.tokens ?? 0)} icon={Gauge} hint={`${fmt(tiers?.free.requests ?? 0)} ${t("requêtes")}`} />
        <StatCard label={t("Tokens payants (30 j)")} value={fmt(tiers?.paid.tokens ?? 0)} icon={Coins} hint={`${fmt(tiers?.paid.requests ?? 0)} ${t("requêtes")}`} />
      </div>

      {!f.keys.length && (
        <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-sm text-amber-900 dark:text-amber-100">
          {t("Aucune clé : les organisations sans fournisseur d'IA n'ont pas d'IA. Créez une clé gratuite sur openrouter.ai (sans carte bancaire) puis ajoutez-la ci-dessous, ou renseignez DOCUMIND_OPENROUTER_API_KEYS sur le serveur.")}
        </div>
      )}

      <Card>
        <CardHeader icon={KeyRound} title={t("Clés API")} description={t("Essayées dans l'ordre : une clé refusée, sans crédit ou limitée passe la main à la suivante. Chiffrées, jamais réaffichées.")} />
        <div className="divide-y divide-border/60 border-t border-border/60">
          {f.keys.map((k) => (
            <div key={k.id} className="flex items-center gap-3 px-5 py-3 text-sm">
              {k.status?.ok ? <CheckCircle2 className="size-4 text-emerald-600" /> : k.status ? <XCircle className="size-4 text-red-600" /> : <KeyRound className="size-4 text-muted-foreground" />}
              <span className="font-mono text-xs">{k.hint}</span>
              <span className="truncate">{k.label || t("Sans libellé")}</span>
              {k.source === "env" && <Badge tone="neutral">{t("Serveur")}</Badge>}
              {k.status?.is_free_tier && <Badge tone="blue">{t("Offre gratuite")}</Badge>}
              <span className="ml-auto text-xs text-muted-foreground">
                {k.status?.error ? k.status.error : k.status?.usage != null ? `${t("consommé")} ${k.status.usage}${k.status.limit != null ? ` / ${k.status.limit}` : ""} $` : ""}
              </span>
              {k.source === "pilot" && (
                <Button size="sm" variant="ghost" aria-label={t("Supprimer la clé")} onClick={async () => {
                  if (await confirm(t("Supprimer cette clé ?"))) run(k.id, () => api(`/platform/openrouter/keys/${k.id}`, { method: "DELETE" }), t("Clé supprimée"));
                }}><Trash2 className="size-4" /></Button>
              )}
            </div>
          ))}
          <form className="grid gap-3 px-5 py-4 sm:grid-cols-[1fr_200px_auto]" onSubmit={(e) => {
            e.preventDefault();
            run("add", () => api("/platform/openrouter/keys", { method: "POST", body: { key: newKey.key, label: newKey.label || null } }), t("Clé ajoutée et vérifiée"))
              .then(() => setNewKey({ key: "", label: "" }));
          }}>
            <Input type="password" autoComplete="off" placeholder="sk-or-v1-…" value={newKey.key} onChange={(e) => setNewKey({ ...newKey, key: e.target.value })} aria-label={t("Nouvelle clé")} />
            <Input placeholder={t("Libellé (facultatif)")} value={newKey.label} onChange={(e) => setNewKey({ ...newKey, label: e.target.value })} aria-label={t("Libellé")} />
            <Button type="submit" disabled={newKey.key.length < 20} loading={busy === "add"}><Plus className="size-4" /> {t("Ajouter")}</Button>
          </form>
        </div>
      </Card>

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
          <Field label={t("Modèle payant (assistants)")} hint={t("Identifiant OpenRouter, ex. anthropic/claude-sonnet-4.5. Vide : gratuit partout.")}>
            <Input value={f.paid_model ?? ""} onChange={(e) => setF({ ...f, paid_model: e.target.value })} placeholder="anthropic/claude-sonnet-4.5" />
          </Field>
          <Field label={t("Modèles payants de secours")} hint={t("Séparés par des virgules")}>
            <Input value={f.paid_fallbacks.join(", ")} onChange={(e) => setF({ ...f, paid_fallbacks: e.target.value.split(",").map((x) => x.trim()).filter(Boolean).slice(0, 4) })} placeholder="openai/gpt-4.1-mini" />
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

      <Card>
        <CardHeader icon={Gauge} title={t("Tokens, mémoire et utilisation")} description={t("Le texte envoyé est raccourci au milieu pour tenir dans la fenêtre du modèle ; une fois le budget payant du jour épuisé, l'organisation passe sur les modèles gratuits.")} />
        <div className="grid gap-4 px-5 pb-5 sm:grid-cols-2 xl:grid-cols-4">
          <Field label={t("Réponse max · gratuit")}><Input type="number" suffix="tokens" value={f.max_output_tokens.free} onChange={(e) => setF({ ...f, max_output_tokens: { ...f.max_output_tokens, free: Number(e.target.value) } })} /></Field>
          <Field label={t("Réponse max · payant")}><Input type="number" suffix="tokens" value={f.max_output_tokens.paid} onChange={(e) => setF({ ...f, max_output_tokens: { ...f.max_output_tokens, paid: Number(e.target.value) } })} /></Field>
          <Field label={t("Part de la fenêtre pour le texte")}><Input type="number" step={0.05} min={0.3} max={0.95} value={f.context_ratio} onChange={(e) => setF({ ...f, context_ratio: Number(e.target.value) })} /></Field>
          <Field label={t("Budget payant / organisation / jour")}><Input type="number" suffix="tokens" value={f.paid_daily_tokens_per_tenant} onChange={(e) => setF({ ...f, paid_daily_tokens_per_tenant: Number(e.target.value) })} /></Field>
          <Field label={t("Scan des modèles gratuits")}><Input type="number" suffix="min" min={5} value={f.scan_interval_minutes} onChange={(e) => setF({ ...f, scan_interval_minutes: Number(e.target.value) })} /></Field>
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
