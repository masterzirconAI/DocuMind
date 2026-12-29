import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, CircleAlert, Globe, KeyRound, Lock, Monitor, Moon, Palette, Server, ShieldCheck, Smartphone, Sun } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { useSessionStore, useUiStore } from "@/stores/session";
import { cn } from "@/utils/format";
import { Avatar, Badge, Button, Card, CardHeader, Field, Input, PageHeader } from "@/components/ui/primitives";
import { locale, t } from "@/i18n";
import { LanguageSwitch } from "@/features/LanguageSwitch";

const CAPABILITY_LABELS: Record<string, string> = {
  ocr: "OCR", antivirus: "Antivirus", storage: "Stockage", ai: "Intelligence artificielle", email: "E-mail (SMTP)",
  embeddings: "Recherche sémantique", redis: "File de traitement (Redis)", environnement: "Environnement", certification: "Certification",
};

/** Simple, explainable strength estimate matching the server rules (10+ chars, upper, lower, digit). */
function strength(p: string): { score: number; label: string; color: string } {
  const rules = [p.length >= 10, /[A-Z]/.test(p), /[a-z]/.test(p), /\d/.test(p), p.length >= 14 || /[^A-Za-z0-9]/.test(p)];
  const score = rules.filter(Boolean).length;
  if (!p) return { score: 0, label: "", color: "bg-muted" };
  if (score <= 2) return { score, label: "Faible", color: "bg-rose-500" };
  if (score <= 4) return { score, label: rules.slice(0, 4).every(Boolean) ? "Correct" : "Insuffisant", color: rules.slice(0, 4).every(Boolean) ? "bg-amber-500" : "bg-rose-500" };
  return { score, label: "Solide", color: "bg-emerald-500" };
}

export default function SettingsPage() {
  const session = useSessionStore((s) => s.session)!;
  const { theme, setTheme } = useUiStore();
  const [pwd, setPwd] = useState({ current_password: "", new_password: "" });
  const [busy, setBusy] = useState(false);
  const health = useQuery({ queryKey: ["health"], queryFn: () => api<{ capabilities: Record<string, string>; redis: string; environment: string }>("/health/ready") });
  const devices = useQuery({ queryKey: ["my-devices"], queryFn: () => api<{ id: string; name: string; created_at: string }[]>("/auth/devices"), enabled: !session.supervision });
  const s = strength(pwd.new_password);

  const changePassword = async () => {
    setBusy(true);
    try {
      await api("/auth/change-password", { method: "POST", body: pwd });
      toast.success("Mot de passe modifié");
      setPwd({ current_password: "", new_password: "" });
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const caps = health.data ? Object.entries({ ...health.data.capabilities, redis: health.data.redis, environnement: health.data.environment }) : [];

  return (
    <>
      <PageHeader title={t("Paramètres")} description={t("Votre compte, l'apparence de l'application et l'état des services.")} />
      <div className="grid max-w-5xl gap-6 lg:grid-cols-[1fr_1fr]">
        <Card className="overflow-hidden lg:col-span-2">
          <div className="relative flex flex-wrap items-center gap-4 bg-gradient-to-r from-primary/10 via-violet-500/10 to-transparent p-6">
            <Avatar name={session.user.full_name} className="size-16 text-lg ring-4" />
            <div className="min-w-0 flex-1">
              <div className="text-lg font-semibold">{session.user.full_name}</div>
              <div className="truncate text-sm text-muted-foreground">{session.user.email}</div>
            </div>
            {session.tenant && <Badge tone="blue">{session.tenant.name}</Badge>}
          </div>
        </Card>

        <Card>
          <CardHeader icon={Palette} title={t("Apparence")} description={t("Choisissez le thème qui vous convient.")} />
          <div className="grid grid-cols-3 gap-3 px-5 pb-5">
            {([["light", Sun, t("Clair")], ["dark", Moon, t("Sombre")], ["system", Monitor, t("Système")]] as const).map(([v, Icon, label]) => (
              <button key={v} type="button" onClick={() => setTheme(v)} aria-pressed={theme === v}
                      className={cn("group overflow-hidden rounded-xl border text-sm font-medium transition",
                                    theme === v ? "border-primary ring-4 ring-primary/10" : "border-border hover:border-primary/40")}>
                <div className={cn("flex h-16 items-end gap-1 p-2", v === "dark" ? "bg-slate-900" : v === "light" ? "bg-slate-50" : "bg-gradient-to-r from-slate-50 to-slate-900")} aria-hidden="true">
                  <span className={cn("h-full w-1/4 rounded", v === "dark" ? "bg-slate-700" : "bg-white shadow-sm")} />
                  <span className="flex h-full flex-1 flex-col gap-1">
                    <span className="h-2 w-3/4 rounded bg-primary/70" />
                    <span className={cn("flex-1 rounded", v === "dark" ? "bg-slate-800" : "bg-white shadow-sm")} />
                  </span>
                </div>
                <div className={cn("flex items-center justify-center gap-1.5 py-2", theme === v && "text-primary")}><Icon className="size-4" /> {label}</div>
              </button>
            ))}
          </div>
          <div className="flex items-center justify-between gap-3 border-t border-border/70 px-5 py-4 text-sm">
            <span className="inline-flex items-center gap-2 font-medium"><Globe className="size-4 text-muted-foreground" /> {t("Langue de l'interface")}</span>
            <LanguageSwitch />
          </div>
        </Card>

        <Card>
          <CardHeader icon={ShieldCheck} title={t("Mot de passe")} description={t("10 caractères min., majuscule, minuscule et chiffre")} />
          <form className="space-y-4 px-5 pb-5" onSubmit={(e) => { e.preventDefault(); void changePassword(); }}>
            <Field label={t("Mot de passe actuel")} required><Input icon={Lock} type="password" autoComplete="current-password" value={pwd.current_password} onChange={(e) => setPwd({ ...pwd, current_password: e.target.value })} /></Field>
            <Field label={t("Nouveau mot de passe")} required>
              <Input icon={KeyRound} type="password" autoComplete="new-password" value={pwd.new_password} onChange={(e) => setPwd({ ...pwd, new_password: e.target.value })} />
            </Field>
            {pwd.new_password && (
              <div className="space-y-1" aria-live="polite">
                <div className="flex gap-1">{[0, 1, 2, 3, 4].map((i) => <span key={i} className={cn("h-1.5 flex-1 rounded-full transition", i < s.score ? s.color : "bg-muted")} />)}</div>
                <div className="text-xs text-muted-foreground">Robustesse : <span className="font-medium text-foreground">{s.label}</span></div>
              </div>
            )}
            <Button type="submit" loading={busy} disabled={!pwd.current_password || !pwd.new_password}>{t("Changer le mot de passe")}</Button>
          </form>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader icon={Smartphone} title={t("Application mobile")} description={t("Dès que vous vous connectez à l'application, chaque connexion au site attend votre accord sur le téléphone.")} />
          <ul className="space-y-2 px-5 pb-5 text-sm">
            {devices.data?.map((d) => (
              <li key={d.id} className="flex items-center gap-3 rounded-xl border border-border/80 px-3.5 py-3">
                <Smartphone className="size-4 text-emerald-600" />
                <span className="flex-1 font-medium">{d.name}</span>
                <span className="text-xs text-muted-foreground">{t("Associé le {date}", { date: new Date(d.created_at).toLocaleDateString(locale) })}</span>
              </li>
            ))}
            {devices.data?.length === 0 && <li className="text-muted-foreground">{t("Aucun téléphone associé : vos connexions ne demandent que votre mot de passe.")}</li>}
            {!!devices.data?.length && <li className="text-xs text-muted-foreground">{t("Un téléphone se retire depuis l'application (Compte), ou par votre administrateur s'il est perdu.")}</li>}
          </ul>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader icon={Server} title={t("État des services")} description={t("Capacités réellement configurées sur cet environnement")} />
          <div className="grid gap-3 px-5 pb-5 sm:grid-cols-2 lg:grid-cols-3">
            {health.isLoading && <div className="text-sm text-muted-foreground">Chargement…</div>}
            {caps.map(([k, v]) => {
              const off = v === "not_configured" || v === "unavailable";
              const info = k === "environnement";
              return (
                <div key={k} className="flex items-center gap-3 rounded-xl border border-border/80 bg-card px-3.5 py-3">
                  <span className={cn("flex size-9 shrink-0 items-center justify-center rounded-lg",
                                      info ? "bg-blue-500/10 text-blue-600" : off ? "bg-amber-500/12 text-amber-600" : "bg-emerald-500/12 text-emerald-600")}>
                    {info ? <Server className="size-4" /> : off ? <CircleAlert className="size-4" /> : <CheckCircle2 className="size-4" />}
                  </span>
                  <div className="min-w-0">
                    <div className="truncate text-sm font-medium">{CAPABILITY_LABELS[k] ?? k.charAt(0).toUpperCase() + k.slice(1).replace(/_/g, " ")}</div>
                    <div className="truncate text-xs text-muted-foreground">{v === "not_configured" ? "Non configuré" : v === "unavailable" ? "Indisponible" : v}</div>
                  </div>
                </div>
              );
            })}
          </div>
        </Card>
      </div>
    </>
  );
}
