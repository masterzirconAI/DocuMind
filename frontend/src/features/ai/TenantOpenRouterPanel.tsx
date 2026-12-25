/** Administration → Intelligence IA: the platform OpenRouter as seen by an organisation, with its own choices. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Gauge, Route } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { t } from "@/i18n";
import { useCan } from "@/stores/session";
import { Badge, Card, CardHeader, Field, Input, Select, Switch } from "@/components/ui/primitives";

interface View {
  available: boolean; in_use: boolean; platform_mode: string; own_provider: string | null; paid_model: string | null;
  pilot_interactive_tier: "paid" | "free";
  settings: { use_platform: boolean; interactive_tier: "free" | "paid" | null; preferred_free: string[]; paid_daily_tokens: number | null };
  free_models: { id: string; name: string; context_length: number; json: boolean }[]; active_free: string[];
  paid_budget: number; paid_used_today: number; pilot_paid_cap: number;
  usage: { tiers: Record<"free" | "paid", { requests: number; tokens: number; errors: number }> };
}

const fmt = (n: number) => new Intl.NumberFormat().format(n);

export function TenantOpenRouterPanel() {
  const can = useCan();
  const admin = can("tenant_settings:administer");
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["ai", "openrouter"], queryFn: () => api<View>("/ai/openrouter") });
  const v = q.data;
  if (!v) return null;
  const put = async (body: Partial<View["settings"]>) => {
    try {
      const out = await api<View>("/ai/openrouter", { method: "PUT", body });
      qc.setQueryData(["ai", "openrouter"], out);
      qc.invalidateQueries({ queryKey: ["ai", "providers"] });
      toast.success(t("Réglages enregistrés"));
    } catch (e) { toast.error((e as Error).message); }
  };
  const s = v.settings;
  const pct = v.paid_budget ? Math.min(100, Math.round((v.paid_used_today / v.paid_budget) * 100)) : 0;

  return (
    <Card data-testid="tenant-openrouter">
      <CardHeader icon={Route} title={t("IA de la plateforme (OpenRouter)")}
                  description={v.available
                    ? (v.in_use ? t("Votre organisation utilise l'IA fournie par la plateforme : modèles gratuits pour les traitements, modèle payant pour les assistants si le Pilote l'a prévu.")
                       : v.own_provider ? `${t("Votre fournisseur")} « ${v.own_provider} » ${t("est utilisé ; l'IA de la plateforme sert de secours automatique.")}`
                       : t("Désactivée pour votre organisation."))
                    : t("Non configurée par le Pilote.")}
                  actions={v.in_use ? <Badge tone="green">{t("Active")}</Badge> : <Badge tone="neutral">{v.available ? t("Secours") : t("Non configurée")}</Badge>} />
      {v.available && (
        <div className="grid gap-4 border-t border-border/60 px-5 py-4 md:grid-cols-2">
          <Field label={t("Utiliser l'IA de la plateforme")} hint={t("Désactivée, votre organisation doit avoir son propre fournisseur.")}>
            <Switch checked={s.use_platform} disabled={!admin} onChange={(x) => put({ use_platform: x })} label={t("Utiliser l'IA de la plateforme")} />
          </Field>
          <Field label={t("Assistants (Lina, Victor, agents)")}>
            <Select value={s.interactive_tier ?? ""} disabled={!admin} onChange={(e) => put({ interactive_tier: (e.target.value || null) as "free" | "paid" | null })}>
              <option value="">{t("Choix du Pilote")} ({v.pilot_interactive_tier === "paid" && v.paid_model ? v.paid_model : t("gratuit")})</option>
              <option value="free">{t("Toujours les modèles gratuits")}</option>
              {v.paid_model && <option value="paid">{t("Modèle payant")} ({v.paid_model})</option>}
            </Select>
          </Field>
          <Field label={t("Modèle gratuit préféré")} hint={`${t("Ordre actuel")} : ${v.active_free.join(" → ")}`}>
            <Select value={s.preferred_free[0] ?? ""} disabled={!admin} onChange={(e) => put({ preferred_free: e.target.value ? [e.target.value] : [] })}>
              <option value="">{t("Automatique (meilleur du dernier scan)")}</option>
              {v.free_models.map((m) => <option key={m.id} value={m.id}>{m.name} · {fmt(m.context_length)} tok</option>)}
            </Select>
          </Field>
          <Field label={t("Budget payant par jour")} hint={`${t("Plafond du Pilote")} : ${fmt(v.pilot_paid_cap)} tokens`}>
            <Input type="number" suffix="tokens" disabled={!admin} defaultValue={s.paid_daily_tokens ?? ""} placeholder={fmt(v.pilot_paid_cap)}
                   onBlur={(e) => put({ paid_daily_tokens: e.target.value ? Number(e.target.value) : null })} />
          </Field>
          <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-xs text-muted-foreground md:col-span-2">
            <span className="inline-flex items-center gap-1.5"><Gauge className="size-3.5" /> {t("Aujourd'hui (payant)")} : {fmt(v.paid_used_today)} / {fmt(v.paid_budget)} ({pct} %)</span>
            <span>{t("30 jours")} · {t("gratuit")} {fmt(v.usage.tiers.free.tokens)} tokens / {fmt(v.usage.tiers.free.requests)} {t("requêtes")}</span>
            <span>{t("payant")} {fmt(v.usage.tiers.paid.tokens)} tokens / {fmt(v.usage.tiers.paid.requests)} {t("requêtes")}</span>
          </div>
        </div>
      )}
    </Card>
  );
}
