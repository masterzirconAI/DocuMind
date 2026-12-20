import { Logo } from "@/components/Logo";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useNavigate, useLocation } from "react-router-dom";
import { useState } from "react";
import { BrainCircuit, Cable, ShieldCheck, Workflow } from "lucide-react";
import { BridgeVisual } from "@/features/auth/BridgeVisual";
import { WhyDocuMind } from "@/features/auth/WhyDocuMind";
import { api, ApiError } from "@/api/client";
import { useSessionStore } from "@/stores/session";
import type { Session } from "@/types/api";
import { Button, Field, Input } from "@/components/ui/primitives";
import { t } from "@/i18n";
import { LanguageSwitch } from "@/features/LanguageSwitch";

const schema = z.object({
  email: z.string().trim().refine((v) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v) || /^[a-zA-Z0-9][a-zA-Z0-9._-]{1,62}$/.test(v),
    t("Adresse e-mail ou identifiant invalide")),
  password: z.string().min(1, t("Mot de passe requis")),
  tenant_slug: z.string().optional(),
});
type FormValues = z.infer<typeof schema>;

export function LoginPage() {
  const setSession = useSessionStore((s) => s.setSession);
  const navigate = useNavigate();
  const location = useLocation();
  const [error, setError] = useState<string | null>(null);
  const [showOrg, setShowOrg] = useState(false);
  const [forgot, setForgot] = useState(false);
  const [forgotEmail, setForgotEmail] = useState("");
  const [sent, setSent] = useState(false);
  const { register, handleSubmit, formState } = useForm<FormValues>({ resolver: zodResolver(schema) });

  const onSubmit = async (values: FormValues) => {
    setError(null);
    try {
      const s = await api<Session>("/auth/login", {
        method: "POST",
        body: { ...values, tenant_slug: values.tenant_slug || null },
      });
      setSession(s);
      useSessionStore.getState().markReady();
      const from = (location.state as { from?: string } | null)?.from;
      navigate(from ?? (s.tenant ? "/" : "/platform"), { replace: true });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t("Connexion impossible"));
    }
  };

  return (
    <div className="grid min-h-full lg:grid-cols-[1.1fr_1fr]">
      <div className="relative hidden max-h-screen overflow-y-auto overflow-x-hidden bg-sidebar p-10 text-sidebar-foreground lg:flex lg:flex-col">
        <div className="absolute inset-0 opacity-[0.15] [background-image:radial-gradient(circle_at_1px_1px,white_1px,transparent_0)] [background-size:24px_24px]" />
        <div className="absolute -right-32 -top-32 size-[28rem] rounded-full bg-blue-500/20 blur-3xl" />
        <div className="relative">
          <Logo markClassName="size-9" className="[&>span:last-child]:text-lg" />
        </div>
        <div className="relative mt-auto max-w-xl">
          <span className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/5 px-3 py-1 text-xs font-medium text-blue-200">
            <span className="size-1.5 rounded-full bg-emerald-400" /> {t("Plateforme d'intelligence documentaire")}
          </span>
          <h1 className="mt-4 text-[2.15rem] font-semibold leading-tight tracking-tight text-white">
            {t("Le pont technologique entre vos documents et vos décisions.")}
          </h1>
          <p className="mt-4 text-base text-sidebar-foreground/80">
            {t("DocuMind relie toutes vos sources à une intelligence qui lit, comprend, orchestre et agit. Vos documents deviennent des données, des processus et des décisions.")}
          </p>
          <div className="mt-6 rounded-2xl border border-white/10 bg-white/[0.03] px-4 py-2">
            <BridgeVisual />
          </div>
          <div className="mt-6 grid grid-cols-3 gap-4 text-sm">
            {[
              { icon: Cable, title: t("Connecter"), text: t("E-mails, scans, cloud, logiciels métier : une seule porte d'entrée.") },
              { icon: BrainCircuit, title: t("Comprendre"), text: t("OCR, classement, extraction et recherche par le sens.") },
              { icon: Workflow, title: t("Orchestrer"), text: t("Workflows, agents IA et projets qui passent à l'action.") },
            ].map(({ icon: Icon, title, text }) => (
              <div key={title}>
                <span className="inline-flex rounded-md bg-white/10 p-1.5"><Icon className="size-4 text-blue-200" /></span>
                <div className="mt-2 font-medium text-white">{title}</div>
                <p className="mt-1 text-[13px] leading-snug text-sidebar-foreground/70">{text}</p>
              </div>
            ))}
          </div>
          <div className="mt-5 flex items-start gap-3 rounded-xl border border-emerald-400/20 bg-emerald-400/[0.06] p-3 text-[13px] text-sidebar-foreground/85" data-testid="trust-banner">
            <ShieldCheck className="mt-0.5 size-4 shrink-0 text-emerald-300" />
            <p>{t("Tous vos documents sont protégés par des règles de sécurité strictes — isolation par organisation, chiffrement, droits par rôle et journal d'audit infalsifiable — sur une plateforme conçue dans le respect du RGPD.")}</p>
          </div>
          <div className="mt-5 flex flex-wrap items-center justify-between gap-3">
          <WhyDocuMind variant="hero" />
          <p className="max-w-sm text-xs text-sidebar-foreground/60" data-testid="made-by">
            {t("Conçu et développé par")}{" "}
            <a href="https://zirconai.fr" target="_blank" rel="noopener noreferrer" className="font-semibold text-white underline-offset-2 hover:underline">ZirconAI</a>
            {" — "}{t("expert en SaaS intelligent, acteur de la transformation technologique européenne.")}
          </p>
          </div>
        </div>
      </div>

      <div className="relative flex items-center justify-center p-6">
        <LanguageSwitch className="absolute right-4 top-4" />
        <div className="w-full max-w-sm">
          <h2 className="text-2xl font-semibold tracking-tight">{t("Connexion")}</h2>
          <p className="mt-1 text-sm text-muted-foreground">{t("Accédez à l'espace documentaire de votre organisation.")}</p>
          <form className="mt-8 space-y-4" onSubmit={handleSubmit(onSubmit)} noValidate>
            <Field label={t("E-mail ou identifiant")} htmlFor="email" error={formState.errors.email?.message}>
              <Input id="email" type="text" inputMode="email" autoCapitalize="none" spellCheck={false} autoComplete="username" autoFocus {...register("email")} />
            </Field>
            <Field label={t("Mot de passe")} htmlFor="password" error={formState.errors.password?.message}>
              <Input id="password" type="password" autoComplete="current-password" {...register("password")} />
            </Field>
            {showOrg ? (
              <Field label={t("Identifiant d'organisation")} htmlFor="tenant" hint={t("Optionnel — ex. acme")}>
                <Input id="tenant" {...register("tenant_slug")} />
              </Field>
            ) : (
              <button type="button" className="text-xs text-primary hover:underline" onClick={() => setShowOrg(true)}>
                {t("Se connecter à une organisation précise")}
              </button>
            )}
            {error && (
              <div className="rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm text-destructive" role="alert">
                {error}
              </div>
            )}
            <Button type="submit" className="w-full" loading={formState.isSubmitting}>
              {t("Se connecter")}
            </Button>
          </form>
          <button type="button" className="mt-4 w-full text-center text-xs text-primary hover:underline" onClick={() => { setForgot(true); setSent(false); }}>
            {t("Mot de passe oublié ?")}
          </button>
          {forgot && (
            <div className="mt-3 space-y-2 rounded-md border p-3">
              {sent ? <p className="text-sm text-muted-foreground">Si un compte existe pour cette adresse, un e-mail vient de partir (lien valable 2 heures). Sans e-mail, contactez votre administrateur.</p> : <>
                <Input type="email" placeholder={t("Votre adresse e-mail")} value={forgotEmail} onChange={(e) => setForgotEmail(e.target.value)} />
                <Button size="sm" variant="outline" className="w-full" disabled={!forgotEmail.includes("@")}
                        onClick={async () => { try { await api("/auth/forgot-password", { method: "POST", body: { email: forgotEmail } }); } finally { setSent(true); } }}>
                  {t("Recevoir un lien de réinitialisation")}
                </Button></>}
            </div>
          )}
          <div className="lg:hidden"><WhyDocuMind /></div>
          <p className="mt-8 text-center text-xs text-muted-foreground">
            {t("Développé par")}{" "}
            <a href="https://zirconai.fr" target="_blank" rel="noopener noreferrer" className="font-medium text-foreground hover:underline">zirconai.fr</a>
            {" · "}{t("Documents protégés, conçu dans le respect du RGPD")}
          </p>
        </div>
      </div>
    </div>
  );
}
