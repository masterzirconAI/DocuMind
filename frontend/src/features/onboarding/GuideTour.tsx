import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Compass, FileUp, GitBranch, Hammer, Search, Sparkles, Users, X } from "lucide-react";
import { useCan, useSessionStore } from "@/stores/session";
import { Button } from "@/components/ui/primitives";
import { LogoMark } from "@/components/Logo";
import { cn } from "@/utils/format";
import { t } from "@/i18n";

type Step = { icon: React.ComponentType<{ className?: string }>; title: string; text: string; go?: { label: string; to: string } };

const KEY = (userId: string) => `dm.guide.v1.${userId}`;

function readSeen(userId: string): boolean {
  try { return localStorage.getItem(KEY(userId)) === "seen"; } catch { return true; }
}
function markSeen(userId: string): void {
  try { localStorage.setItem(KEY(userId), "seen"); } catch { /* storage unavailable */ }
}

/** Short usage guide: opens by itself on a person's first visit, then from the small floating compass. */
export function GuideTour() {
  const session = useSessionStore((s) => s.session);
  const can = useCan();
  const navigate = useNavigate();
  const userId = session?.user.id ?? "";
  const [open, setOpen] = useState(false);
  const [i, setI] = useState(0);
  const trialEnds = session?.tenant?.trial_ends_at ?? null;
  const daysLeft = trialEnds ? Math.max(0, Math.ceil((new Date(trialEnds).getTime() - Date.now()) / 86_400_000)) : null;

  useEffect(() => {
    // automated browsers (end-to-end tests) skip the automatic opening; the compass still opens the guide
    if (userId && !readSeen(userId) && !navigator.webdriver) { const timer = setTimeout(() => setOpen(true), 900); return () => clearTimeout(timer); }
  }, [userId]);

  const steps = useMemo<Step[]>(() => {
    const s: Step[] = [
      { icon: Compass, title: t("Bienvenue dans Doctasens AI"),
        text: daysLeft !== null
          ? t("Votre démo est complète : tous les modules sont ouverts pendant {d} jour(s), dans des limites d'usage (5 utilisateurs, 500 documents, 2 Go). Ce guide vous montre l'essentiel en une minute.", { d: daysLeft })
          : t("La GED qui lit, classe et retrouve vos documents. Ce guide vous montre l'essentiel en une minute.") },
      { icon: FileUp, title: t("1. Déposez vos documents"),
        text: t("Glissez vos fichiers dans « Documents » (PDF, scans, Word, Excel…). Ils sont océrisés, classés et leurs informations clés sont extraites automatiquement ; vous validez si besoin."),
        go: { label: t("Ouvrir Documents"), to: "/documents" } },
      { icon: Search, title: t("2. Retrouvez en une seconde"),
        text: t("Cherchez dans le texte, filtrez par type, statut ou métadonnée, ou posez une question à Lina : elle répond avec ses sources."),
        go: { label: t("Demander à Lina"), to: "/lina" } },
      { icon: GitBranch, title: t("3. Faites circuler"),
        text: t("Lancez un workflow de validation, assignez un document, faites-le signer ou partagez-le avec un externe. « Mes tâches » et le poste de traitement montrent ce qui vous attend."),
        go: { label: t("Mes tâches"), to: "/tasks" } },
      { icon: Sparkles, title: t("4. Victor vous aide partout"),
        text: t("Le bouton Victor, sur chaque écran, compte, cherche, prépare des rapports ou rédige un document. Il propose ; vous confirmez."),
        go: { label: t("Essayer Victor"), to: "/victor" } },
    ];
    if (can("tenant_settings:administer")) {
      s.push({ icon: Hammer, title: t("5. Construisez votre structure"),
        text: t("En mode Configuration, le Smart Builder crée vos types de documents et workflows à partir d'un Excel ou d'une phrase. Vous vérifiez avant de publier."),
        go: { label: t("Ouvrir le Smart Builder"), to: "/admin/builder" } });
      s.push({ icon: Users, title: t("6. Invitez vos collègues"),
        text: t("Ajoutez vos collègues et donnez-leur un rôle : ils verront ce guide à leur première connexion."),
        go: { label: t("Utilisateurs"), to: "/admin/users" } });
    }
    return s;
  }, [can, daysLeft]);

  if (!session?.tenant || session.supervision) return null;
  const close = () => { setOpen(false); markSeen(userId); };
  const step = steps[Math.min(i, steps.length - 1)];
  const last = i >= steps.length - 1;

  return (
    <>
      <button type="button" onClick={() => { setI(0); setOpen(true); }} aria-label={t("Guide d'utilisation")} title={t("Guide d'utilisation")}
              className={cn("fixed right-3 z-30", trialEnds ? "top-[6.75rem]" : "top-[4.5rem]") + " flex size-8 items-center justify-center rounded-full border bg-card/80 text-muted-foreground opacity-70 shadow-sm backdrop-blur transition hover:opacity-100 hover:text-primary focus-visible:opacity-100 print:hidden"}>
        <Compass className="size-4" />
      </button>
      {open && (
        <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/30 p-4 sm:items-center" role="dialog" aria-modal="true" aria-labelledby="guide-title"
             onKeyDown={(e) => { if (e.key === "Escape") close(); if (e.key === "ArrowRight" && !last) setI(i + 1); if (e.key === "ArrowLeft" && i > 0) setI(i - 1); }}>
          <div className="relative w-full max-w-md overflow-hidden rounded-2xl border bg-card shadow-2xl">
            <button type="button" onClick={close} aria-label={t("Fermer le guide")} className="absolute right-3 top-3 rounded-md p-1 text-muted-foreground hover:bg-muted"><X className="size-4" /></button>
            <div className="flex items-center gap-3 border-b bg-gradient-to-r from-primary/10 to-transparent px-5 py-4">
              {i === 0 ? <LogoMark className="size-9" /> : <span className="flex size-9 items-center justify-center rounded-xl bg-primary/10 text-primary"><step.icon className="size-5" /></span>}
              <h2 id="guide-title" className="pr-6 text-base font-semibold">{step.title}</h2>
            </div>
            <div className="px-5 py-4">
              <p className="text-sm leading-relaxed text-muted-foreground">{step.text}</p>
              {step.go && (
                <button type="button" className="mt-3 text-sm font-medium text-primary hover:underline"
                        onClick={() => { close(); navigate(step.go!.to); }}>{step.go.label}</button>
              )}
            </div>
            <div className="flex items-center gap-2 border-t px-5 py-3">
              <div className="flex gap-1" aria-label={t("Étape {n} sur {m}", { n: i + 1, m: steps.length })}>
                {steps.map((_, k) => (
                  <button key={k} type="button" aria-label={t("Étape {n}", { n: k + 1 })} onClick={() => setI(k)}
                          className={cn("h-1.5 rounded-full transition-all", k === i ? "w-5 bg-primary" : "w-1.5 bg-muted-foreground/30")} />
                ))}
              </div>
              <span className="ml-auto" />
              {i > 0 && <Button size="sm" variant="ghost" onClick={() => setI(i - 1)}>{t("Précédent")}</Button>}
              {last ? <Button size="sm" onClick={close}>{t("C'est parti")}</Button> : <Button size="sm" onClick={() => setI(i + 1)}>{t("Suivant")}</Button>}
            </div>
          </div>
        </div>
      )}
    </>
  );
}
