import { Logo } from "@/components/Logo";
import { BetaBanner } from "@/features/beta/BetaBanner";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Link, useNavigate, useLocation, useSearchParams } from "react-router-dom";
import { useEffect, useState } from "react";
import {
  ArrowLeft, ArrowRight, BrainCircuit, Building2, Cable, Eye, EyeOff, FileLock2, Hourglass, KeyRound, Lock, MailCheck, Rocket,
  ShieldCheck, UserRound, Workflow,
} from "lucide-react";
import { TreeVisual } from "@/features/auth/TreeVisual";
import { WhyDocuMind } from "@/features/auth/WhyDocuMind";
import { ZirconShieldStamp } from "@/features/auth/ZirconShieldStamp";
import { ApprovalWait } from "@/features/auth/ApprovalWait";
import { DemoSignupForm } from "@/features/demo/DemoSignupForm";
import { api, ApiError, API_BASE, refreshSession } from "@/api/client";
import { GoogleLogo, MicrosoftLogo } from "@/features/auth/ProviderLogos";
import { useSessionStore } from "@/stores/session";
import type { ApprovalState, Session } from "@/types/api";
import { Button } from "@/components/ui/primitives";
import { t } from "@/i18n";
import { LanguageSwitch } from "@/features/LanguageSwitch";
import { cn } from "@/utils/format";

const schema = z.object({
  email: z.string().trim().refine((v) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v) || /^[a-zA-Z0-9][a-zA-Z0-9._-]{1,62}$/.test(v),
    t("Adresse e-mail ou identifiant invalide")),
  password: z.string().min(1, t("Mot de passe requis")),
  tenant_slug: z.string().optional(),
});
type FormValues = z.infer<typeof schema>;

const PILLARS = [
  { icon: Cable, title: "Connecter", text: "E-mails, scans, cloud, logiciels métier : une seule porte d'entrée." },
  { icon: BrainCircuit, title: "Comprendre", text: "OCR, classement, extraction et recherche par le sens." },
  { icon: Workflow, title: "Orchestrer", text: "Workflows, agents IA et projets qui passent à l'action." },
];
const SSO_ERRORS: Record<string, string> = {
  sso_no_account: "Aucun compte n'existe pour cette adresse. Demandez à votre administrateur de vous inviter.",
  sso_email_unverified: "Votre fournisseur n'a pas confirmé cette adresse e-mail.",
  sso_not_configured: "Cette connexion n'est pas configurée.",
  sso_cancelled: "Connexion annulée.",
  sso_state: "La session de connexion a expiré. Réessayez.",
  sso_unreachable: "Le fournisseur de connexion est injoignable pour le moment.",
  account_disabled: "Ce compte est désactivé.",
  demo_expired: "Votre démo gratuite est terminée. Contactez-nous pour retrouver votre espace et vos documents.",
  no_tenant: "Votre compte n'est rattaché à aucune organisation active.",
};
const TRUST = ["Chiffrement", "Isolation par organisation", "Audit infalsifiable", "Conçu pour le RGPD"];

/** The EU flag's ring of twelve stars, drawn small. */
function EuStars({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden="true">
      <rect width="24" height="24" rx="6" fill="#1e3a8a" />
      {Array.from({ length: 12 }, (_, i) => {
        const a = (i * Math.PI) / 6;
        return <circle key={i} cx={12 + Math.cos(a) * 6.4} cy={12 + Math.sin(a) * 6.4} r="1.15" fill="#facc15" />;
      })}
    </svg>
  );
}

/** Input with a leading icon and an optional trailing control, matching the design system's focus ring. */
function IconInput({ icon: Icon, invalid, trailing, className, ...props }: React.InputHTMLAttributes<HTMLInputElement> & {
  icon: React.ComponentType<{ className?: string }>; invalid?: boolean; trailing?: React.ReactNode;
}) {
  return (
    <div className={cn("group relative flex items-center rounded-xl border bg-background shadow-sm transition focus-within:border-primary focus-within:ring-4 focus-within:ring-primary/10",
                       invalid && "border-destructive focus-within:border-destructive focus-within:ring-destructive/10")}>
      <Icon className="pointer-events-none absolute left-3.5 size-4 text-muted-foreground transition group-focus-within:text-primary" />
      <input className={cn("h-11 w-full rounded-xl bg-transparent pl-10 pr-3 text-sm outline-none placeholder:text-muted-foreground/70", trailing && "pr-11", className)}
             aria-invalid={invalid || undefined} {...props} />
      {trailing && <div className="absolute right-1.5">{trailing}</div>}
    </div>
  );
}

export function LoginPage() {
  const setSession = useSessionStore((s) => s.setSession);
  const navigate = useNavigate();
  const location = useLocation();
  const [error, setError] = useState<string | null>(null);
  const [showOrg, setShowOrg] = useState(false);
  const [showPwd, setShowPwd] = useState(false);
  const [params] = useSearchParams();
  const [view, setView] = useState<"login" | "forgot" | "demo" | "approval">(
    params.get("sso") === "approval" ? "approval" : params.get("start") === "demo" ? "demo" : "login");
  const [approval, setApproval] = useState<ApprovalState | undefined>();
  const [demo, setDemo] = useState<{ enabled: boolean; days: number }>({ enabled: false, days: 3 });
  const demoExpired = params.get("demo") === "expired";
  const [sso, setSso] = useState<{ id: "google" | "microsoft"; label: string; enabled: boolean; organisation?: boolean; required?: boolean }[]>([
    { id: "google", label: "Google", enabled: false }, { id: "microsoft", label: "Microsoft", enabled: false }]);
  const [ssoNote, setSsoNote] = useState<string | null>(null);
  useEffect(() => {
    api<{ enabled: boolean; days: number }>("/auth/demo").then(setDemo).catch(() => setDemo({ enabled: false, days: 3 }));
    api<typeof sso>("/auth/sso/providers").then(setSso).catch(() => undefined);
  }, []);
  useEffect(() => {
    // Back from Google / Microsoft: the session cookie is set, fetch the session like a page reload would.
    if (params.get("sso") === "ok") {
      void refreshSession().then((s) => {
        if (s) { useSessionStore.getState().markReady(); navigate(s.tenant ? "/" : "/platform", { replace: true }); }
        else setError(t("La connexion n'a pas pu être finalisée. Réessayez."));
      });
    } else if (params.get("sso") === "error") {
      setError(t(SSO_ERRORS[params.get("reason") ?? ""] ?? "La connexion externe a échoué. Réessayez ou utilisez votre mot de passe."));
    }
  }, [params, navigate]);
  const [forgotEmail, setForgotEmail] = useState("");
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState(false);
  const { register, handleSubmit, formState, getValues } = useForm<FormValues>({ resolver: zodResolver(schema) });
  const typedEmail = () => (getValues("email") ?? "").trim().toLowerCase();
  // Once an address is typed, ask which sign-ins apply: an organisation may have its own (and require it).
  const discover = (email: string) => {
    if (!email.includes("@")) return;
    api<typeof sso>(`/auth/sso/providers?email=${encodeURIComponent(email)}`).then(setSso).catch(() => undefined);
  };
  const startSso = (p: (typeof sso)[number]) => {
    if (!p.enabled) { setSsoNote(t("La connexion {label} n'est pas encore configurée par l'équipe plateforme.").replace("{label}", p.label)); return; }
    const email = typedEmail();
    window.location.assign(`${API_BASE}/auth/sso/${p.id}/start${email.includes("@") ? `?email=${encodeURIComponent(email)}` : ""}`);
  };
  const orgSso = sso.find((p) => p.organisation && p.enabled);

  const enter = (s: Session) => {
    setSession(s);
    useSessionStore.getState().markReady();
    const from = (location.state as { from?: string } | null)?.from;
    navigate(from ?? (s.tenant ? "/" : "/platform"), { replace: true });
  };

  const onSubmit = async (values: FormValues) => {
    setError(null);
    try {
      const s = await api<Session | (ApprovalState & { approval_required: true })>("/auth/login", { method: "POST", body: { ...values, tenant_slug: values.tenant_slug || null } });
      if ("approval_required" in s) { setApproval(s); setView("approval"); return; }
      enter(s);
    } catch (e) {
      if (e instanceof ApiError && e.code === "sso_required") {
        discover(values.email.trim().toLowerCase());
        setError(t("Votre organisation demande de se connecter avec son compte professionnel : utilisez le bouton ci-dessous."));
        return;
      }
      setError(e instanceof ApiError && e.code === "demo_expired"
        ? t("Votre démo gratuite est terminée. Contactez-nous pour retrouver votre espace et vos documents.")
        : e instanceof ApiError ? e.message : t("Connexion impossible"));
    }
  };

  const sendReset = async () => {
    setSending(true);
    try { await api("/auth/forgot-password", { method: "POST", body: { email: forgotEmail } }); } catch { /* same answer either way */ }
    setSending(false);
    setSent(true);
  };

  return (
    <div className="flex min-h-screen flex-col">
    <BetaBanner />
    <div className="grid flex-1 lg:grid-cols-[1.08fr_1fr]">
      {/* ------------------------------------------------------------------ story */}
      <aside className="relative hidden h-[calc(100vh-1.75rem)] overflow-hidden bg-sidebar text-sidebar-foreground lg:block">
        <div className="absolute inset-0 opacity-[0.12] [background-image:radial-gradient(circle_at_1px_1px,white_1px,transparent_0)] [background-size:22px_22px]" />
        <div className="absolute -right-40 -top-40 size-[30rem] rounded-full bg-blue-500/25 blur-3xl" />
        <div className="absolute -bottom-48 -left-24 size-[26rem] rounded-full bg-indigo-500/15 blur-3xl" />

        <div className="relative flex h-full flex-col overflow-y-auto scrollbar-none px-10 py-8 xl:px-14">
          <header className="flex items-center justify-between gap-4">
            <Logo markClassName="size-9" className="[&>span:last-child]:text-lg" />
            <span className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/5 px-3 py-1 text-[11px] font-medium text-blue-200">
              <span className="size-1.5 animate-pulse rounded-full bg-emerald-400" /> {t("Plateforme d'intelligence documentaire")}
            </span>
          </header>

          <main className="my-auto max-w-xl py-6">
            <h1 className="text-[2.1rem] font-semibold leading-[1.15] tracking-tight text-white">
              {t("Le pont technologique entre vos documents et vos décisions.")}
            </h1>
            <p className="mt-4 max-w-lg text-[15px] leading-relaxed text-sidebar-foreground/75">
              {t("Filewit AI relie toutes vos sources à une intelligence qui lit, comprend, orchestre et agit. Vos documents deviennent des données, des processus et des décisions.")}
            </p>
            {demo.enabled && (
              <button type="button" onClick={() => setView("demo")} data-testid="hero-demo"
                      className="group mt-4 inline-flex items-center gap-2 rounded-full bg-white px-4 py-2 text-sm font-semibold text-indigo-700 shadow-lg shadow-indigo-950/30 transition hover:bg-blue-50">
                <Rocket className="size-4" /> {t("Démarrer une démo gratuite")}
                <span className="rounded-full bg-indigo-100 px-2 py-0.5 text-[11px] font-semibold text-indigo-700">{demo.days} {t("jours offerts")}</span>
                <ArrowRight className="size-4 transition group-hover:translate-x-0.5" />
              </button>
            )}

            <div className="mt-5 [@media(max-height:700px)]:hidden">
              <TreeVisual />
            </div>

            <ol className="mt-5 grid grid-cols-3 gap-3">
              {PILLARS.map(({ icon: Icon, title, text }, i) => (
                <li key={title} className="rounded-xl border border-white/10 bg-white/[0.03] p-3.5">
                  <div className="flex items-center gap-2">
                    <span className="flex size-7 items-center justify-center rounded-lg bg-blue-400/15"><Icon className="size-4 text-blue-200" /></span>
                    <span className="text-[11px] font-semibold text-blue-200/70">0{i + 1}</span>
                  </div>
                  <div className="mt-2.5 text-sm font-semibold text-white">{t(title)}</div>
                  <p className="mt-1 text-[12.5px] leading-snug text-sidebar-foreground/65 [@media(max-height:960px)]:hidden">{t(text)}</p>
                </li>
              ))}
            </ol>

            <figure className="mt-6 border-l-2 border-blue-400/60 pl-4 [@media(max-height:820px)]:hidden" data-testid="quote">
              <blockquote className="text-[15px] italic leading-relaxed text-white/90">
                « {t("Vos documents ne dorment plus dans des dossiers : ils travaillent pour vous. L'intelligence artificielle propose, l'humain décide.")} »
              </blockquote>
              <figcaption className="mt-2 text-xs text-sidebar-foreground/60">— {t("L'équipe ZirconAI, créatrice de Filewit AI")}</figcaption>
            </figure>
          </main>

          <footer className="space-y-4 border-t border-white/10 pt-5">
            <div className="flex items-start gap-3" data-testid="trust-banner">
              <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-emerald-400/10"><ShieldCheck className="size-4 text-emerald-300" /></span>
              <div className="min-w-0">
                <p className="text-[13px] leading-snug text-sidebar-foreground/85">
                  {t("Tous vos documents sont protégés par des règles de sécurité strictes, sur une plateforme conçue dans le respect du RGPD.")}
                </p>
                <ul className="mt-2 flex flex-wrap gap-1.5 [@media(max-height:800px)]:hidden">
                  {TRUST.map((x) => <li key={x} className="rounded-full border border-white/10 bg-white/5 px-2 py-0.5 text-[11px] text-sidebar-foreground/75">{t(x)}</li>)}
                </ul>
              </div>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="text-xs text-sidebar-foreground/55" data-testid="made-by">
                {t("Conçu et développé par")}{" "}
                <a href="https://zirconai.fr" target="_blank" rel="noopener noreferrer" className="font-semibold text-white underline-offset-2 hover:underline">ZirconAI</a> · <Link to="/about" className="font-semibold text-white underline-offset-2 hover:underline">{t("Découvrir la plateforme")}</Link>
                <span className="block">{t("expert en SaaS intelligent, acteur de la transformation technologique européenne.")}</span>
              </p>
              <WhyDocuMind variant="hero" />
            </div>
          </footer>
        </div>
      </aside>

      {/* ------------------------------------------------------------------ authentication */}
      <section className="relative flex min-h-screen flex-col bg-gradient-to-b from-background to-muted/40">
        <div className="pointer-events-none absolute inset-0 opacity-[0.5] [background-image:radial-gradient(circle_at_1px_1px,hsl(var(--border))_1px,transparent_0)] [background-size:22px_22px] [mask-image:radial-gradient(ellipse_at_center,black_30%,transparent_75%)]" />
        <div className="relative flex items-center justify-between p-5">
          <div className="lg:invisible"><Logo markClassName="size-8" tone="dark" /></div>
          <LanguageSwitch />
        </div>

        <div className="relative flex flex-1 items-center justify-center px-5 pb-10">
          <div className={cn("w-full py-4 transition-[max-width]", view === "demo" ? "max-w-[520px]" : "max-w-[460px]")}>
            <div className="relative overflow-hidden rounded-3xl border bg-card/95 p-7 shadow-2xl shadow-indigo-950/[0.08] ring-1 ring-black/[0.02] backdrop-blur sm:p-9">
              <span className="pointer-events-none absolute inset-x-0 top-0 h-1 bg-gradient-to-r from-blue-500 via-indigo-500 to-violet-500" aria-hidden="true" />
              {view === "demo" ? (
                <DemoSignupForm days={demo.days} onBack={() => setView("login")} />
              ) : view === "approval" ? (
                <ApprovalWait initial={approval} onSession={enter} onBack={() => { setApproval(undefined); setView("login"); navigate("/login", { replace: true, state: location.state }); }} />
              ) : view === "login" ? (
                <>
                  <div className="mb-6 flex items-center gap-3">
                    <span className="flex size-11 items-center justify-center rounded-xl bg-primary/10 text-primary"><FileLock2 className="size-5" /></span>
                    <div>
                      <h2 className="text-xl font-semibold tracking-tight">{t("Connexion")}</h2>
                      <p className="text-sm text-muted-foreground">{t("Accédez à l'espace documentaire de votre organisation.")}</p>
                    </div>
                  </div>

                  {demoExpired && (
                    <div className="mb-4 flex items-start gap-2.5 rounded-xl border border-amber-300 bg-amber-50 px-3 py-2.5 text-[13px] text-amber-900" role="status" data-testid="demo-expired">
                      <Hourglass className="mt-0.5 size-4 shrink-0" />
                      {t("Votre démo gratuite est terminée. Vos documents sont conservés : contactez-nous pour poursuivre avec une offre.")}
                    </div>
                  )}
                  <form className="space-y-4" onSubmit={handleSubmit(onSubmit)} noValidate>
                    <div className="space-y-1.5">
                      <label htmlFor="email" className="text-sm font-medium">{t("E-mail ou identifiant")}</label>
                      <IconInput id="email" icon={UserRound} type="text" inputMode="email" autoCapitalize="none" spellCheck={false} autoComplete="username" autoFocus
                                 placeholder={t("vous@entreprise.fr")} invalid={!!formState.errors.email} {...register("email", { onBlur: (ev) => discover(String(ev.target.value).trim().toLowerCase()) })} />
                      {formState.errors.email && <p className="text-xs text-destructive">{formState.errors.email.message}</p>}
                    </div>

                    <div className="space-y-1.5">
                      <div className="flex items-center justify-between">
                        <label htmlFor="password" className="text-sm font-medium">{t("Mot de passe")}</label>
                        <button type="button" className="text-xs font-medium text-primary hover:underline" onClick={() => { setView("forgot"); setSent(false); }}>
                          {t("Mot de passe oublié ?")}
                        </button>
                      </div>
                      <IconInput id="password" icon={Lock} type={showPwd ? "text" : "password"} autoComplete="current-password" placeholder="••••••••"
                                 invalid={!!formState.errors.password} {...register("password")}
                                 trailing={<button type="button" onClick={() => setShowPwd((v) => !v)} aria-label={showPwd ? t("Masquer le mot de passe") : t("Afficher le mot de passe")}
                                                   className="flex size-8 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground">
                                   {showPwd ? <EyeOff className="size-4" /> : <Eye className="size-4" />}</button>} />
                      {formState.errors.password && <p className="text-xs text-destructive">{formState.errors.password.message}</p>}
                    </div>

                    {showOrg ? (
                      <div className="space-y-1.5">
                        <label htmlFor="tenant" className="text-sm font-medium">{t("Identifiant d'organisation")} <span className="font-normal text-muted-foreground">({t("optionnel")})</span></label>
                        <IconInput id="tenant" icon={Building2} placeholder="acme" autoCapitalize="none" {...register("tenant_slug")} />
                      </div>
                    ) : (
                      <button type="button" className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground" onClick={() => setShowOrg(true)}>
                        <Building2 className="size-3.5" /> {t("Se connecter à une organisation précise")}
                      </button>
                    )}

                    {error && (
                      <div className="flex items-start gap-2 rounded-xl border border-destructive/30 bg-destructive/5 px-3 py-2.5 text-sm text-destructive" role="alert">
                        <KeyRound className="mt-0.5 size-4 shrink-0" /> {error}
                      </div>
                    )}

                    <Button type="submit" className="group h-11 w-full rounded-xl text-[15px] shadow-lg shadow-primary/20" loading={formState.isSubmitting}>
                      {t("Se connecter")} <ArrowRight className="transition group-hover:translate-x-0.5" />
                    </Button>
                  </form>

                  <div className="mt-5 flex items-center gap-3 text-xs text-muted-foreground">
                    <span className="h-px flex-1 bg-border" /> {t("ou continuer avec")} <span className="h-px flex-1 bg-border" />
                  </div>
                  {orgSso && (
                    <div className="mt-3 rounded-xl border border-indigo-200 bg-indigo-50 px-3 py-2 text-center text-[12.5px] text-indigo-900 dark:border-indigo-900 dark:bg-indigo-950/40 dark:text-indigo-100" data-testid="org-sso-hint">
                      {orgSso.required
                        ? t("Votre organisation se connecte avec {label} : le mot de passe n'est pas utilisé.").replace("{label}", orgSso.label)
                        : t("Votre organisation propose la connexion avec {label}.").replace("{label}", orgSso.label)}
                    </div>
                  )}
                  <div className="mt-3 grid grid-cols-2 gap-2.5" data-testid="sso-buttons">
                    {sso.map((p) => (
                      <button key={p.id} type="button" onClick={() => startSso(p)} data-testid={`sso-${p.id}`}
                              title={p.enabled ? undefined : t("Pas encore configurée")}
                              className={cn("flex h-11 items-center justify-center gap-2.5 rounded-xl border border-slate-300 bg-white text-sm font-semibold text-slate-800 shadow-sm transition hover:bg-slate-50 hover:shadow focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-primary/20 dark:border-slate-200",
                                            p.organisation && p.enabled && "border-indigo-400 ring-4 ring-indigo-500/15")}>
                        {p.id === "google" ? <GoogleLogo className="size-5" /> : <MicrosoftLogo className="size-5" />} {p.label}
                      </button>
                    ))}
                  </div>
                  {ssoNote && <p className="mt-2 text-center text-xs text-muted-foreground" role="status">{ssoNote}</p>}

                  {demo.enabled && (
                    <>
                      <div className="mb-4 mt-6 flex items-center gap-3 text-xs text-muted-foreground">
                        <span className="h-px flex-1 bg-border" /> {t("Nouveau sur Filewit AI ?")} <span className="h-px flex-1 bg-border" />
                      </div>
                      <button type="button" onClick={() => setView("demo")} data-testid="start-demo"
                              className="group flex w-full items-center gap-3 rounded-xl border border-indigo-200 bg-gradient-to-r from-indigo-50 to-blue-50 px-4 py-3 text-left transition hover:border-indigo-300 hover:shadow-md hover:shadow-indigo-500/10">
                        <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-gradient-to-br from-blue-500 to-indigo-600 text-white"><Rocket className="size-4" /></span>
                        <span className="min-w-0 flex-1">
                          <span className="block text-sm font-semibold text-indigo-900">{t("Démarrer une démo gratuite")}</span>
                          <span className="block text-xs text-indigo-900/60">{demo.days} {t("jours offerts · votre propre espace · sans carte bancaire")}</span>
                        </span>
                        <ArrowRight className="size-4 text-indigo-500 transition group-hover:translate-x-0.5" />
                      </button>
                    </>
                  )}
                </>
              ) : (
                <div className="space-y-5">
                  <button type="button" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground" onClick={() => setView("login")}>
                    <ArrowLeft className="size-4" /> {t("Retour à la connexion")}
                  </button>
                  {sent ? (
                    <div className="space-y-3 text-center">
                      <span className="mx-auto flex size-12 items-center justify-center rounded-full bg-success/10 text-success"><MailCheck className="size-6" /></span>
                      <h2 className="text-lg font-semibold">{t("Vérifiez votre messagerie")}</h2>
                      <p className="text-sm text-muted-foreground">{t("Si un compte existe pour cette adresse, un e-mail vient de partir (lien valable 2 heures). Sans e-mail, contactez votre administrateur.")}</p>
                    </div>
                  ) : (
                    <>
                      <div>
                        <h2 className="text-xl font-semibold tracking-tight">{t("Mot de passe oublié")}</h2>
                        <p className="mt-1 text-sm text-muted-foreground">{t("Indiquez votre adresse : nous vous envoyons un lien pour choisir un nouveau mot de passe.")}</p>
                      </div>
                      <IconInput icon={UserRound} type="email" autoFocus placeholder={t("Votre adresse e-mail")} value={forgotEmail}
                                 onChange={(e) => setForgotEmail(e.target.value)} aria-label={t("Votre adresse e-mail")} />
                      <Button type="button" className="h-11 w-full rounded-xl" loading={sending} disabled={!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(forgotEmail)} onClick={sendReset}>
                        {t("Recevoir un lien de réinitialisation")}
                      </Button>
                    </>
                  )}
                </div>
              )}
            </div>

            <div className="mt-4 lg:hidden"><WhyDocuMind /></div>
          </div>
        </div>

        <footer className="relative flex min-h-[72px] items-center justify-center gap-2 px-20 pb-4 sm:px-24 text-center text-xs text-muted-foreground" data-testid="eu-footer">
          <EuStars className="size-4 shrink-0" />
          <span>{t("Données hébergées en Europe, sous RGPD")}</span>
        </footer>
        <ZirconShieldStamp />
      </section>
    </div>
    </div>
  );
}
