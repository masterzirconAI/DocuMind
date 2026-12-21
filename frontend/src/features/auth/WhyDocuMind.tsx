import { useState } from "react";
import { BadgeEuro, BrainCircuit, Cable, CircleHelp, Gauge, Layers, ShieldCheck, Workflow } from "lucide-react";
import { t } from "@/i18n";
import { Dialog } from "@/components/ui/overlay";

const SECTIONS = [
  { id: "gains", icon: Gauge, title: "Ce que vous gagnez", points: [
    "Moins de saisie : l'OCR et l'IA lisent les documents, proposent le type et remplissent les métadonnées ; une personne valide.",
    "Retrouver en secondes : recherche plein texte et par le sens, sur le contenu même des scans.",
    "Moins d'oublis : circuits de validation, relances et échéances de conservation suivis automatiquement.",
    "Des décisions mieux étayées : Lina répond en citant ses sources, Victor produit des rapports, les agents IA préparent le travail.",
  ] },
  { id: "features", icon: BrainCircuit, title: "Les fonctionnalités", points: [
    "GED complète : dossiers, versions, extraction / restitution, corbeille, classeurs, notes et discussions.",
    "Intelligence : classement, extraction, découpage des lots, résumés, assistant Lina, orchestrateur Victor, agents spécialisés.",
    "Processus : workflows à états, signature électronique, certification, demandes d'information, conservation et blocage juridique.",
    "Pilotage : tableaux de bord, rapports partagés, gestion de projets (Scrum, Kanban, cycle en V) avec analyse de santé.",
  ] },
  { id: "flex", icon: Layers, title: "La souplesse", points: [
    "Sans développement : types de documents, champs, règles de nommage, workflows et événements se configurent à l'écran.",
    "Multiservices : chaque service (comptabilité, RH, transport…) a son espace, ses types et ses droits, avec des référentiels partageables.",
    "Socles métier prêts à installer : PME, cabinet comptable, RH-paie, transit-transport.",
    "Interface en français et en anglais, utilisable sur mobile.",
  ] },
  { id: "connect", icon: Cable, title: "Connecté à vos ressources", points: [
    "Import automatique depuis une boîte e-mail, SharePoint, Google Drive, Amazon S3, Azure Blob, SFTP ou un dossier surveillé.",
    "Stockage au choix : serveur local, S3, Azure ou Cloudflare R2.",
    "API par clés et webhooks signés pour relier ERP, logiciels comptables et outils métier.",
    "Modèles d'IA au choix (OpenAI, Anthropic, Gemini, Azure, compatibles OpenAI), avec vos propres clés.",
  ] },
  { id: "cost", icon: BadgeEuro, title: "Un coût maîtrisé", points: [
    "Vous payez les utilisateurs et les modules dont vous avez besoin, et vous en ajoutez quand vous grandissez.",
    "La consommation d'IA est mesurée en crédits, avec des quotas par organisation et par agent : pas de mauvaise surprise.",
    "Aucune infrastructure à gérer en SaaS ; installation sur vos serveurs possible.",
    "Les fonctions non configurées sont affichées comme telles : vous ne payez pas pour des promesses.",
  ] },
  { id: "security", icon: ShieldCheck, title: "La confiance", points: [
    "Chaque organisation est isolée jusque dans la base de données ; droits par rôle, par groupe et par type de document.",
    "Clés et secrets chiffrés, journal d'audit chaîné et infalsifiable, partages externes limités dans le temps.",
    "L'IA propose, l'humain décide : aucune action importante n'est faite sans validation.",
  ] },
] as const;

/** Public "Why Doctasens AI?" help on the sign-in page. */
export function WhyDocuMind({ variant = "link" }: { variant?: "link" | "hero" }) {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<string>("gains");
  const current = SECTIONS.find((s) => s.id === tab) ?? SECTIONS[0];
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} data-testid="why-documind"
              className={variant === "hero"
                ? "inline-flex items-center gap-2 rounded-lg border border-white/15 bg-white/10 px-3 py-2 text-sm font-medium text-white hover:bg-white/15"
                : "mt-6 inline-flex w-full items-center justify-center gap-2 rounded-md border px-3 py-2 text-sm text-muted-foreground hover:bg-muted"}>
        <CircleHelp className="size-4" /> {t("Pourquoi Doctasens AI ?")}
      </button>
      <Dialog open={open} onOpenChange={setOpen} size="xl" title={t("Ce que Doctasens AI change pour vous")}
              description={t("Plus qu'un outil de stockage : un pont entre vos documents, vos outils et vos décisions.")}>
        <div className="grid gap-4 md:grid-cols-[200px_1fr]">
          <nav className="flex gap-1 overflow-x-auto md:flex-col" aria-label={t("Rubriques")}>
            {SECTIONS.map((s) => (
              <button key={s.id} onClick={() => setTab(s.id)}
                      className={`flex shrink-0 items-center gap-2 rounded-md px-3 py-2 text-left text-sm ${tab === s.id ? "bg-accent font-medium text-accent-foreground" : "text-muted-foreground hover:bg-muted"}`}>
                <s.icon className="size-4" /> {t(s.title)}
              </button>
            ))}
          </nav>
          <div>
            <h3 className="flex items-center gap-2 text-base font-semibold"><current.icon className="size-5 text-primary" /> {t(current.title)}</h3>
            <ul className="mt-3 space-y-3">
              {current.points.map((p) => (
                <li key={p} className="flex gap-3 text-sm leading-relaxed">
                  <Workflow className="mt-0.5 size-4 shrink-0 text-primary/60" /> <span>{t(p)}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </Dialog>
    </>
  );
}
