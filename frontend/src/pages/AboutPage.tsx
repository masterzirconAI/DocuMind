import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight, BadgeCheck, Blocks, BrainCircuit, Building2, Cable, Check, Cloud, FileLock2, FileSearch, Fingerprint, Globe2,
  KeyRound, Layers, Lock, Mail, MessageSquareText, Rocket, ScanText, ScrollText, ShieldCheck, Signature, Sparkles, Users, Workflow,
} from "lucide-react";
import { api } from "@/api/client";
import { Logo } from "@/components/Logo";
import { BetaBanner } from "@/features/beta/BetaBanner";
import { TreeVisual } from "@/features/auth/TreeVisual";
import { ZirconShieldStamp } from "@/features/auth/ZirconShieldStamp";
import { formatBytes } from "@/utils/format";
import { ModuleIcon } from "@/components/ui/moduleIcons";

type Offers = {
  plans: { code: string; name: string; description: string | null; max_users: number; max_storage_bytes: number; monthly_ai_credits: number;
           modules: { code: string; label: string }[] }[];
  module_prices: { module: string; label: string; billing_mode: string; unit_price_cents: number; currency: string }[];
  demo: { enabled: boolean; days: number };
};

const STEPS = [
  { icon: Building2, title: "Votre espace, rien qu'à vous", text: "Chaque organisation reçoit un espace isolé : ses utilisateurs, ses services, ses règles. Aucune donnée n'est visible d'une autre organisation." },
  { icon: Cable, title: "Vos documents arrivent seuls", text: "Glisser-déposer, boîte e-mail, SharePoint, Google Drive, S3, SFTP ou dossier surveillé : tout converge au même endroit." },
  { icon: BrainCircuit, title: "L'IA les comprend", text: "OCR, classement par type, extraction des métadonnées, découpage des lots scannés. L'humain valide ce qui compte." },
  { icon: Workflow, title: "Vos équipes décident", text: "Circuits de validation, signatures électroniques, partages sécurisés et rapports : le document devient une décision." },
];
const FEATURES = [
  { icon: ScanText, title: "OCR et lecture intelligente", text: "PDF, scans, images, Word, Excel : le texte est extrait et indexé." },
  { icon: Sparkles, title: "Classement automatique", text: "Factures, contrats, bulletins… reconnus et rangés avec leurs champs clés." },
  { icon: FileSearch, title: "Recherche par le sens", text: "Retrouvez un document par ce qu'il dit, pas seulement par son nom." },
  { icon: MessageSquareText, title: "Assistants Lina et Victor", text: "Posez une question, obtenez une réponse sourcée dans vos propres documents." },
  { icon: Signature, title: "Signature et certification", text: "Signature électronique avec preuves, cachet de l'organisation vérifiable par QR code." },
  { icon: ScrollText, title: "Conservation maîtrisée", text: "Durées de conservation, blocage juridique, destruction uniquement sur décision." },
];
const OPTIONS = [
  { icon: Cloud, title: "Le stockage de votre choix", text: "Stockage de la plateforme, ou votre propre Cloudflare R2, Amazon S3, Azure Blob ou Azure Files." },
  { icon: KeyRound, title: "Connexion Google ou Microsoft", text: "Vos collaborateurs se connectent avec leur compte professionnel, en option obligatoire." },
  { icon: Globe2, title: "Vos domaines vous appartiennent", text: "Les adresses de votre domaine vérifié sont gérées par votre organisation, et par elle seule." },
  { icon: Layers, title: "Services et socles métier", text: "Comptabilité, RH, transport, administration… des modèles prêts à l'emploi, par service." },
  { icon: Blocks, title: "Modules à la carte", text: "Activez seulement ce dont vous avez besoin : IA, workflows, connecteurs, projets, reporting." },
  { icon: Mail, title: "E-mails à vos couleurs", text: "Les messages envoyés portent le nom et le logo de votre entreprise." },
];
const SECURITY = [
  { icon: Lock, title: "Isolation stricte", text: "Chaque requête est filtrée par organisation, jusque dans la base de données (row-level security)." },
  { icon: FileLock2, title: "Secrets chiffrés", text: "Clés de stockage, d'IA ou de connexion chiffrées, jamais réaffichées." },
  { icon: Fingerprint, title: "Intégrité vérifiée", text: "Chaque fichier est contrôlé par empreinte SHA-256 à l'écriture." },
  { icon: ScrollText, title: "Journal d'audit inaltérable", text: "Les actions sensibles sont tracées dans un journal chaîné, impossible à réécrire." },
  { icon: Users, title: "Droits par rôle", text: "Rôles, groupes, accès par type de document et droit de téléchargement." },
  { icon: Globe2, title: "Hébergé en Europe", text: "Données hébergées dans l'Union européenne, traitements conformes au RGPD." },
];

function priceLabel(o: Offers | null): string | null {
  if (!o?.module_prices.length) return null;
  const min = Math.min(...o.module_prices.map((p) => p.unit_price_cents));
  return `Modules à partir de ${(min / 100).toLocaleString("fr-FR", { style: "currency", currency: o.module_prices[0].currency })} / an`;
}

export default function AboutPage() {
  const [offers, setOffers] = useState<Offers | null>(null);
  useEffect(() => {
    document.title = "Filewit AI — la GED intelligente";
    api<Offers>("/public/offers").then(setOffers).catch(() => setOffers(null));
  }, []);
  const demoDays = offers?.demo.days ?? 3;
  const from = priceLabel(offers);

  return (
    <div className="min-h-screen bg-white text-slate-900">
      <BetaBanner />
      {/* hero */}
      <header className="relative overflow-hidden bg-[#070b24] text-white">
        <div className="pointer-events-none absolute -left-32 -top-32 size-[520px] rounded-full bg-blue-600/25 blur-[120px]" aria-hidden="true" />
        <div className="pointer-events-none absolute -bottom-40 right-0 size-[520px] rounded-full bg-violet-600/20 blur-[120px]" aria-hidden="true" />
        <nav className="relative mx-auto flex max-w-6xl items-center justify-between px-6 py-5">
          <Logo />
          <div className="hidden items-center gap-7 text-sm text-blue-100/80 md:flex">
            <a href="#fonctionnement" className="hover:text-white">Fonctionnement</a>
            <a href="#options" className="hover:text-white">Options</a>
            <a href="#securite" className="hover:text-white">Sécurité</a>
            <a href="#offres" className="hover:text-white">Offres</a>
          </div>
          <Link to="/login" className="rounded-full border border-white/20 px-4 py-1.5 text-sm font-medium hover:bg-white/10">Se connecter</Link>
        </nav>
        <div className="relative mx-auto grid max-w-6xl items-center gap-10 px-6 pb-20 pt-10 lg:grid-cols-[1.05fr_1fr]">
          <div>
            <h1 className="text-4xl font-semibold leading-[1.08] tracking-tight sm:text-5xl">
              Vos documents ne dorment plus.<br />Ils <span className="bg-gradient-to-r from-sky-300 to-violet-300 bg-clip-text text-transparent">éclairent vos décisions</span>.
            </h1>
            <p className="mt-5 max-w-xl text-lg leading-relaxed text-blue-100/80">
              Filewit AI est la GED intelligente de ZirconAI : elle collecte vos documents, les lit, les classe, les relie et les met au service
              de vos équipes, dans un espace sécurisé propre à votre organisation.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              {(offers?.demo.enabled ?? true) && (
                <Link to="/login?start=demo" className="group inline-flex items-center gap-2 rounded-full bg-white px-5 py-3 text-sm font-semibold text-indigo-700 shadow-xl shadow-indigo-950/40 hover:bg-blue-50">
                  <Rocket className="size-4" /> Démarrer une démo gratuite · {demoDays} jours
                  <ArrowRight className="size-4 transition group-hover:translate-x-0.5" />
                </Link>
              )}
              <a href="#offres" className="inline-flex items-center gap-2 rounded-full border border-white/25 px-5 py-3 text-sm font-semibold hover:bg-white/10">Voir les offres</a>
            </div>
            <div className="mt-8 flex flex-wrap gap-x-6 gap-y-2 text-[13px] text-blue-100/70">
              <span className="inline-flex items-center gap-1.5"><Check className="size-4 text-emerald-300" /> Sans carte bancaire</span>
              <span className="inline-flex items-center gap-1.5"><Check className="size-4 text-emerald-300" /> Hébergé en Europe</span>
              <span className="inline-flex items-center gap-1.5"><Check className="size-4 text-emerald-300" /> Votre espace prêt en quelques secondes</span>
            </div>
          </div>
          <div className="rounded-3xl border border-white/10 bg-white/[0.04] p-4 backdrop-blur"><TreeVisual /></div>
        </div>
      </header>

      {/* how it works inside a tenant */}
      <section id="fonctionnement" className="mx-auto max-w-6xl px-6 py-20">
        <h2 className="max-w-2xl text-3xl font-semibold tracking-tight">Comment ça marche dans votre organisation</h2>
        <p className="mt-3 max-w-2xl text-slate-600">Quatre temps, du document brut à la décision. Tout se passe dans l'espace de votre organisation, que vous administrez vous-même.</p>
        <ol className="mt-10 grid gap-5 md:grid-cols-2 lg:grid-cols-4">
          {STEPS.map((s, i) => (
            <li key={s.title} className="relative rounded-2xl border border-slate-200 bg-white p-6 shadow-[0_8px_28px_-14px_rgba(30,41,99,0.18)]">
              <div className="flex items-center justify-between">
                <span className="flex size-11 items-center justify-center rounded-xl bg-gradient-to-br from-blue-600 via-indigo-600 to-violet-600 text-white shadow-lg shadow-indigo-500/30"><s.icon className="size-5" /></span>
                <span className="text-3xl font-semibold text-slate-200">{i + 1}</span>
              </div>
              <h3 className="mt-5 font-semibold">{s.title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-slate-600">{s.text}</p>
            </li>
          ))}
        </ol>
      </section>

      {/* intelligent DMS */}
      <section className="bg-slate-50/80 py-20">
        <div className="mx-auto max-w-6xl px-6">
          <h2 className="text-3xl font-semibold tracking-tight">Une GED qui comprend ce qu'elle range</h2>
          <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map((f) => (
              <div key={f.title} className="rounded-2xl border border-slate-200 bg-white p-6">
                <f.icon className="size-6 text-indigo-600" />
                <h3 className="mt-4 font-semibold">{f.title}</h3>
                <p className="mt-1.5 text-sm leading-relaxed text-slate-600">{f.text}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* per-tenant options */}
      <section id="options" className="mx-auto max-w-6xl px-6 py-20">
        <h2 className="max-w-2xl text-3xl font-semibold tracking-tight">Chaque organisation règle sa plateforme</h2>
        <p className="mt-3 max-w-2xl text-slate-600">Votre administrateur garde la main : où sont stockés les fichiers, comment on se connecte, qui fait partie de l'organisation.</p>
        <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {OPTIONS.map((o) => (
            <div key={o.title} className="flex gap-4 rounded-2xl border border-slate-200 p-5 transition hover:border-indigo-200 hover:shadow-[0_8px_28px_-14px_rgba(79,70,229,0.35)]">
              <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600"><o.icon className="size-5" /></span>
              <div><h3 className="font-semibold">{o.title}</h3><p className="mt-1 text-sm leading-relaxed text-slate-600">{o.text}</p></div>
            </div>
          ))}
        </div>
      </section>

      {/* security */}
      <section id="securite" className="relative overflow-hidden bg-[#070b24] py-20 text-white">
        <div className="pointer-events-none absolute right-[-10%] top-[-30%] size-[480px] rounded-full bg-indigo-600/25 blur-[120px]" aria-hidden="true" />
        <div className="relative mx-auto max-w-6xl px-6">
          <div className="flex items-center gap-3"><ShieldCheck className="size-7 text-sky-300" /><h2 className="text-3xl font-semibold tracking-tight">La sécurité des données, d'abord</h2></div>
          <p className="mt-3 max-w-2xl text-blue-100/75">Vos documents sont votre patrimoine. La plateforme est conçue pour qu'ils restent les vôtres, à chaque étape.</p>
          <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {SECURITY.map((s) => (
              <div key={s.title} className="rounded-2xl border border-white/10 bg-white/[0.04] p-5">
                <s.icon className="size-5 text-sky-300" />
                <h3 className="mt-3 font-semibold">{s.title}</h3>
                <p className="mt-1 text-sm leading-relaxed text-blue-100/70">{s.text}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* offers */}
      <section id="offres" className="mx-auto max-w-6xl px-6 py-20">
        <h2 className="text-3xl font-semibold tracking-tight">Des offres qui grandissent avec vous</h2>
        <p className="mt-3 max-w-2xl text-slate-600">Commencez par une démo gratuite, puis choisissez le pack adapté. {from ?? "Tarifs sur devis, selon les modules activés."}</p>
        <div className="mt-10 grid gap-5 lg:grid-cols-4">
          <div className="flex flex-col rounded-3xl bg-gradient-to-br from-blue-600 via-indigo-600 to-violet-600 p-6 text-white shadow-2xl shadow-indigo-500/30">
            <Rocket className="size-6" />
            <h3 className="mt-4 text-xl font-semibold">Démo gratuite</h3>
            <div className="mt-1 text-4xl font-semibold">{demoDays} jours</div>
            <p className="mt-3 text-sm text-blue-50/90">Votre propre espace, vous en êtes l'administrateur. Sans carte bancaire.</p>
            <ul className="mt-5 flex-1 space-y-2 text-sm">
              {["Dépôt et OCR", "Classement par l'IA", "Workflows et partages", "Reporting"].map((x) => <li key={x} className="flex gap-2"><Check className="size-4 shrink-0" />{x}</li>)}
            </ul>
            <Link to="/login?start=demo" className="mt-6 inline-flex items-center justify-center gap-2 rounded-full bg-white px-4 py-2.5 text-sm font-semibold text-indigo-700 hover:bg-blue-50">Démarrer <ArrowRight className="size-4" /></Link>
          </div>
          {(offers?.plans ?? []).slice(0, 3).map((p, i) => (
            <div key={p.code} className={`flex flex-col rounded-3xl border p-6 ${i === 1 ? "border-indigo-300 shadow-[0_16px_40px_-18px_rgba(79,70,229,0.45)]" : "border-slate-200"}`}>
              <div className="flex items-center justify-between"><h3 className="text-xl font-semibold">{p.name}</h3>
                {i === 1 && <span className="inline-flex items-center gap-1 rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-semibold text-indigo-700"><BadgeCheck className="size-3.5" /> Le plus choisi</span>}</div>
              {p.description && <p className="mt-1 text-sm text-slate-500">{p.description}</p>}
              <dl className="mt-4 divide-y divide-slate-100 rounded-2xl bg-slate-50 px-4 text-sm">
                {[[Users, p.max_users.toLocaleString("fr-FR"), "utilisateurs"], [Cloud, formatBytes(p.max_storage_bytes), "de stockage"],
                  [Sparkles, p.monthly_ai_credits.toLocaleString("fr-FR"), "crédits IA par mois"]].map(([Icon, v, l]) => {
                  const I = Icon as typeof Users;
                  return (
                    <div key={String(l)} className="flex items-center gap-2.5 py-2">
                      <I className="size-4 text-indigo-600" /><dt className="font-semibold tabular-nums">{String(v)}</dt><dd className="text-slate-500">{String(l)}</dd>
                    </div>
                  );
                })}
              </dl>
              <ul className="mt-5 flex-1 space-y-1.5 text-sm text-slate-700">
                {p.modules.slice(0, 8).map((m) => <li key={m.code} className="flex items-start gap-2"><ModuleIcon code={m.code} size="sm" className="mt-px" />{m.label}</li>)}
                {p.modules.length > 8 && <li className="pl-6 text-slate-500">+ {p.modules.length - 8} autres modules</li>}
              </ul>
              <Link to="/login?start=demo" className={`mt-6 inline-flex items-center justify-center gap-2 rounded-full px-4 py-2.5 text-sm font-semibold ${i === 1 ? "bg-indigo-600 text-white hover:bg-indigo-700" : "border border-slate-300 hover:bg-slate-50"}`}>
                Essayer gratuitement
              </Link>
            </div>
          ))}
        </div>
        {offers && !offers.plans.length && <p className="mt-6 text-sm text-slate-500">Les offres seront bientôt publiées. Contactez-nous pour un devis.</p>}
      </section>

      {/* closing */}
      <section className="mx-auto max-w-6xl px-6 pb-20">
        <div className="flex flex-col items-start justify-between gap-6 rounded-3xl border border-slate-200 bg-gradient-to-br from-slate-50 to-indigo-50/60 p-8 md:flex-row md:items-center">
          <div>
            <h2 className="text-2xl font-semibold tracking-tight">Prêt à voir vos documents travailler pour vous ?</h2>
            <p className="mt-2 text-slate-600">Ouvrez votre espace en quelques secondes. Si l'essai vous convainc, vos documents restent en place.</p>
          </div>
          <Link to="/login?start=demo" className="inline-flex shrink-0 items-center gap-2 rounded-full bg-gradient-to-r from-blue-600 to-violet-600 px-6 py-3 text-sm font-semibold text-white shadow-lg shadow-indigo-500/30 hover:brightness-110">
            <Rocket className="size-4" /> Démarrer ma démo gratuite
          </Link>
        </div>
      </section>

      <footer className="relative border-t border-slate-200">
        <div className="mx-auto flex max-w-6xl flex-col items-start justify-between gap-4 px-6 py-8 pr-24 text-sm text-slate-500 md:flex-row md:items-center">
          <div className="flex items-center gap-3"><Logo tone="dark" /><span>· conçu et développé par <a href="https://zirconai.fr" className="font-medium text-slate-700 hover:underline" target="_blank" rel="noopener noreferrer">ZirconAI</a></span></div>
          <span>Données hébergées en Europe, sous RGPD.</span>
        </div>
        <ZirconShieldStamp />
      </footer>
    </div>
  );
}
