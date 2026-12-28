import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useNavigate } from "react-router-dom";
import { ArrowLeft, Building2, CalendarClock, Check, KeyRound, Lock, Mail, Rocket, ShieldCheck, UserRound } from "lucide-react";
import { api, ApiError } from "@/api/client";
import { useSessionStore } from "@/stores/session";
import type { Session } from "@/types/api";
import { Button } from "@/components/ui/primitives";
import { t } from "@/i18n";
import { cn, formatDateTime } from "@/utils/format";

const RULES = [
  { test: (v: string) => v.length >= 10, label: "10 caractères" },
  { test: (v: string) => /[a-z]/.test(v), label: "une minuscule" },
  { test: (v: string) => /[A-Z]/.test(v), label: "une majuscule" },
  { test: (v: string) => /\d/.test(v), label: "un chiffre" },
];

const schema = z.object({
  full_name: z.string().trim().min(2, t("Indiquez votre nom")),
  email: z.string().trim().email(t("Adresse e-mail invalide")),
  organisation: z.string().trim().min(2, t("Indiquez le nom de votre organisation")),
  password: z.string().refine((v) => RULES.every((r) => r.test(v)), t("Le mot de passe ne respecte pas les règles")),
  accept_terms: z.literal(true, { message: t("Votre accord est nécessaire pour créer la démo") }),
});
type Values = z.infer<typeof schema>;

const ERRORS: Record<string, string> = {
  email_taken: "Un compte existe déjà avec cette adresse : connectez-vous ou utilisez « Mot de passe oublié ».",
  rate_limited: "Trop de démos créées depuis cette connexion. Réessayez dans une heure.",
  demo_disabled: "La démo gratuite n'est pas disponible pour le moment.",
  weak_password: "Le mot de passe ne respecte pas les règles.",
  domain_claimed: "Votre organisation utilise déjà Doctasens AI : demandez un accès à son administrateur.",
  organisation_had_demo: "Votre organisation a déjà eu une démo.",
};

type Check = { status: "ok" | "email_taken" | "domain_claimed" | "organisation_had_demo"; pro?: boolean; organisation?: string;
               trial_ends_at?: string | null; expired?: boolean; admin?: string | null; can_extend?: boolean; extend_days?: number };

type Field = React.InputHTMLAttributes<HTMLInputElement> & { icon: React.ComponentType<{ className?: string }>; invalid?: boolean };
function Input({ icon: Icon, invalid, ...props }: Field) {
  return (
    <div className={cn("group relative flex items-center rounded-xl border bg-background shadow-sm transition focus-within:border-primary focus-within:ring-4 focus-within:ring-primary/10",
                       invalid && "border-destructive")}>
      <Icon className="pointer-events-none absolute left-3.5 size-4 text-muted-foreground group-focus-within:text-primary" />
      <input className="h-11 w-full rounded-xl bg-transparent pl-10 pr-3 text-sm outline-none placeholder:text-muted-foreground/70" aria-invalid={invalid || undefined} {...props} />
    </div>
  );
}

/** "Démarrer une démo gratuite": creates the visitor's organisation, makes them its administrator, signs them in. */
export function DemoSignupForm({ days, onBack }: { days: number; onBack: () => void }) {
  const navigate = useNavigate();
  const setSession = useSessionStore((s) => s.setSession);
  const [error, setError] = useState<string | null>(null);
  const [check, setCheck] = useState<Check | null>(null);
  const [extended, setExtended] = useState<string | null>(null);
  const [extending, setExtending] = useState(false);
  const { register, handleSubmit, watch, formState, getValues } = useForm<Values>({ resolver: zodResolver(schema) });
  const runCheck = async (email: string): Promise<Check | null> => {
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email.trim())) return null;
    try {
      const c = await api<Check>("/auth/demo-check", { method: "POST", body: { email: email.trim(), organisation: getValues("organisation") || null } });
      setCheck(c);
      return c;
    } catch { return null; }
  };
  const extend = async () => {
    setExtending(true);
    try {
      const r = await api<{ organisation: string; trial_ends_at: string }>("/auth/demo-extend", { method: "POST", body: { email: getValues("email").trim() } });
      setExtended(formatDateTime(r.trial_ends_at));
      setCheck((c) => c && { ...c, can_extend: false, expired: false });
    } catch (e) { setError(e instanceof ApiError ? t(e.message) : t("Prolongation impossible pour le moment")); } finally { setExtending(false); }
  };
  const pwd = watch("password") ?? "";
  const err = formState.errors;

  const onSubmit = async (v: Values) => {
    setError(null);
    const c = await runCheck(v.email);
    if (c && c.status === "organisation_had_demo") return;  // the panel above explains and offers the extension
    try {
      const s = await api<Session>("/auth/demo-signup", { method: "POST", body: v });
      setSession(s);
      useSessionStore.getState().markReady();
      navigate("/", { replace: true, state: { welcomeDemo: true } });
    } catch (e) {
      setError(e instanceof ApiError ? t(ERRORS[e.code] ?? e.message) : t("Création impossible pour le moment"));
    }
  };

  return (
    <div className="space-y-5" data-testid="demo-signup">
      <button type="button" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground" onClick={onBack}>
        <ArrowLeft className="size-4" /> {t("J'ai déjà un compte")}
      </button>
      <div className="flex items-start gap-3">
        <span className="flex size-11 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-blue-500 to-indigo-600 text-white shadow-md shadow-indigo-500/30">
          <Rocket className="size-5" />
        </span>
        <div>
          <h2 className="text-xl font-semibold tracking-tight">{t("Votre démo gratuite")}</h2>
          <p className="text-sm text-muted-foreground">
            {t("Votre propre espace, prêt en quelques secondes. Gratuit pendant")} {days} {t("jours, sans carte bancaire.")}
          </p>
        </div>
      </div>

      <form className="space-y-3.5" onSubmit={handleSubmit(onSubmit)} noValidate>
        <div className="grid gap-3.5 sm:grid-cols-2">
          <div className="space-y-1.5">
            <label htmlFor="demo-name" className="text-sm font-medium">{t("Nom complet")}</label>
            <Input id="demo-name" icon={UserRound} autoComplete="name" placeholder={t("Inès Martin")} invalid={!!err.full_name} {...register("full_name")} />
            {err.full_name && <p className="text-xs text-destructive">{err.full_name.message}</p>}
          </div>
          <div className="space-y-1.5">
            <label htmlFor="demo-org" className="text-sm font-medium">{t("Organisation (votre espace)")}</label>
            <Input id="demo-org" icon={Building2} autoComplete="organization" placeholder={t("Atelier Lumière")} invalid={!!err.organisation} {...register("organisation")} />
            {err.organisation && <p className="text-xs text-destructive">{err.organisation.message}</p>}
          </div>
        </div>
        <div className="space-y-1.5">
          <label htmlFor="demo-email" className="text-sm font-medium">{t("E-mail professionnel")}</label>
          <Input id="demo-email" icon={Mail} type="email" autoComplete="email" placeholder={t("vous@entreprise.fr")} invalid={!!err.email}
                 {...register("email", { onBlur: (e) => { setExtended(null); void runCheck(e.target.value); } })} />
          {err.email && <p className="text-xs text-destructive">{err.email.message}</p>}
          {check?.status === "email_taken" && <p className="text-xs text-destructive">{t(ERRORS.email_taken)}</p>}
          {check?.status === "domain_claimed" && <p className="text-xs text-destructive">{t(ERRORS.domain_claimed)}</p>}
          {check?.status === "organisation_had_demo" && (
            <div className="space-y-2 rounded-xl border border-amber-300 bg-amber-50 p-3 text-[13px] text-amber-900" role="status" data-testid="demo-already">
              <p>
                <strong>{t("Votre organisation a déjà eu une démo")}</strong> {check.organisation ? `(« ${check.organisation} »)` : ""}.{" "}
                {check.expired ? t("Elle est terminée.") : check.trial_ends_at ? `${t("Elle reste active jusqu'au")} ${formatDateTime(check.trial_ends_at)}.` : ""}
                {check.admin && <> {t("Son administrateur")} ({check.admin}) {t("peut vous inviter.")}</>}
              </p>
              {extended ? (
                <p className="font-medium text-emerald-800">{t("Démo prolongée jusqu'au")} {extended}. {t("L'administrateur de votre organisation est prévenu.")}</p>
              ) : check.can_extend ? (
                <Button type="button" size="sm" variant="outline" loading={extending} onClick={extend}>
                  {t("Prolonger la démo de {d} jours", { d: check.extend_days ?? 3 })}
                </Button>
              ) : (
                <p>{t("La démo a déjà été prolongée. Contactez-nous pour continuer avec Doctasens AI.")}</p>
              )}
            </div>
          )}
        </div>
        <div className="space-y-1.5">
          <label htmlFor="demo-password" className="text-sm font-medium">{t("Mot de passe")}</label>
          <Input id="demo-password" icon={Lock} type="password" autoComplete="new-password" placeholder="••••••••••" invalid={!!err.password} {...register("password")} />
          <ul className="flex flex-wrap gap-1.5 pt-0.5" aria-label={t("Règles du mot de passe")}>
            {RULES.map((r) => {
              const ok = r.test(pwd);
              return (
                <li key={r.label} className={cn("inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] transition",
                                                ok ? "border-emerald-300 bg-emerald-50 text-emerald-700" : "text-muted-foreground")}>
                  {ok && <Check className="size-3" />}{t(r.label)}
                </li>
              );
            })}
          </ul>
        </div>

        <label className="flex cursor-pointer items-start gap-2.5 rounded-xl border bg-muted/30 p-3 text-[12.5px] leading-snug text-muted-foreground">
          <input type="checkbox" className="mt-0.5 size-4 accent-[hsl(var(--primary))]" {...register("accept_terms")} />
          <span>{t("J'accepte que mes informations servent à créer et faire fonctionner cette démo. Elles sont hébergées en Europe et traitées conformément au RGPD.")}</span>
        </label>
        {err.accept_terms && <p className="-mt-2 text-xs text-destructive">{err.accept_terms.message}</p>}

        {error && (
          <div className="flex items-start gap-2 rounded-xl border border-destructive/30 bg-destructive/5 px-3 py-2.5 text-sm text-destructive" role="alert">
            <KeyRound className="mt-0.5 size-4 shrink-0" /> {error}
          </div>
        )}

        <Button type="submit" className="h-11 w-full rounded-xl text-[15px] shadow-lg shadow-primary/20" loading={formState.isSubmitting}>
          {t("Créer mon espace de démo")}
        </Button>
      </form>

      <ul className="grid gap-2 border-t pt-4 text-[12.5px] text-muted-foreground">
        <li className="flex items-center gap-2"><ShieldCheck className="size-4 text-primary" /> {t("Vous êtes administrateur de votre organisation, avec une licence Démo.")}</li>
        <li className="flex items-center gap-2"><CalendarClock className="size-4 text-primary" /> {t("Un rappel affiche le temps restant ; la démo s'arrête seule au bout de")} {days} {t("jours.")}</li>
      </ul>
    </div>
  );
}
