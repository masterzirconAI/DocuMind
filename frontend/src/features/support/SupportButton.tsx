import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { Bug, Plus, X } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { recentErrors } from "@/stores/errors";
import { useSessionStore } from "@/stores/session";
import { Button, Field, Input, Select, Textarea } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";

const MODULES: [string, string][] = [
  ["/documents", "Documents"], ["/validation", "Validation"], ["/processing", "Traitements"], ["/objects", "Référentiels"],
  ["/lina", "Assistant Lina"], ["/victor", "Victor"], ["/tasks", "Tâches & workflows"], ["/admin/workflows", "Workflows"],
  ["/shares", "Partages externes"], ["/admin", "Administration"], ["/licences", "Licences"], ["/", "Tableau de bord"],
];
export const moduleFor = (path: string) => MODULES.find(([p]) => p === "/" ? path === "/" : path.startsWith(p))?.[1] ?? "Général";

/** Small "report a problem" icon: opens a ticket pre-filled with a synthesis of the recent errors, which the user edits freely. */
export function SupportButton({ className }: { className?: string }) {
  const loc = useLocation();
  const navigate = useNavigate();
  const session = useSessionStore((s) => s.session);
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [priority, setPriority] = useState("normal");
  const [lines, setLines] = useState<string[]>([]);
  const [extra, setExtra] = useState("");
  const [busy, setBusy] = useState(false);
  const module = moduleFor(loc.pathname);

  const start = () => {
    const errs = recentErrors();
    const nav = navigator as Navigator & { userAgentData?: { platform?: string } };
    setLines([
      `Page : ${loc.pathname}${loc.search}`,
      `Organisation : ${session?.tenant?.name ?? "—"}`,
      `Navigateur : ${nav.userAgentData?.platform ?? ""} ${navigator.userAgent.split(") ").pop() ?? ""}`.trim(),
      ...errs.map((e) => `${new Date(e.at).toLocaleTimeString("fr-FR")} ${e.message}`),
    ]);
    setTitle(errs.length ? `Erreur dans ${module}` : "");
    setDescription(errs.length ? `${errs.length} erreur(s) récente(s) détectée(s). Ce que je faisais :\n` : "");
    setOpen(true);
  };
  const send = async () => {
    setBusy(true);
    try {
      const t = await api<{ number: number; handled_by: string }>("/support/tickets", { method: "POST", body: { module, title, description, priority, context: lines } });
      toast.success(t.handled_by === "agent" ? `Ticket n°${t.number} : l'agent support vous répond` : `Ticket n°${t.number} envoyé au support`,
                    { action: { label: "Voir", onClick: () => navigate("/support") } });
      setOpen(false);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <button className={className ?? "rounded-md p-2 text-muted-foreground hover:bg-muted"} onClick={start}
              title={`Signaler un problème — ${module}`} aria-label="Signaler un problème">
        <Bug className="size-4" />
      </button>
      <Dialog open={open} onOpenChange={setOpen} title={`Signaler une anomalie — ${module}`} size="lg"
              description="La synthèse ci-dessous est pré-remplie à partir des erreurs récentes : modifiez, ajoutez ou supprimez librement chaque élément."
              footer={<><Button variant="outline" onClick={() => setOpen(false)}>Annuler</Button>
                <Button onClick={send} disabled={busy || title.trim().length < 3 || description.trim().length < 3}>Envoyer au support</Button></>}>
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-[1fr_160px]">
            <Field label="Titre"><Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Ex. : l'import d'un PDF échoue" /></Field>
            <Field label="Priorité">
              <Select value={priority} onChange={(e) => setPriority(e.target.value)}>
                <option value="low">Basse</option><option value="normal">Normale</option><option value="high">Haute</option><option value="urgent">Urgente</option>
              </Select>
            </Field>
          </div>
          <Field label="Description"><Textarea rows={4} value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
          <Field label="Pré-synthèse technique" hint="Ces lignes sont jointes au ticket. Retirez ce que vous ne voulez pas partager.">
            <ul className="max-h-52 space-y-1 overflow-y-auto rounded-md border p-2 text-xs">
              {lines.map((l, i) => (
                <li key={i} className="flex items-start gap-2">
                  <input className="h-7 flex-1 rounded border bg-background px-2 font-mono" value={l}
                         onChange={(e) => setLines(lines.map((x, j) => (j === i ? e.target.value : x)))} />
                  <button className="p-1 text-muted-foreground hover:text-destructive" onClick={() => setLines(lines.filter((_, j) => j !== i))} aria-label="Supprimer"><X className="size-3.5" /></button>
                </li>
              ))}
              {lines.length === 0 && <li className="text-muted-foreground">Aucun élément.</li>}
            </ul>
            <div className="mt-2 flex gap-2">
              <Input value={extra} onChange={(e) => setExtra(e.target.value)} placeholder="Ajouter un élément…" className="h-8"
                     onKeyDown={(e) => { if (e.key === "Enter" && extra.trim()) { setLines([...lines, extra.trim()]); setExtra(""); } }} />
              <Button size="sm" variant="outline" disabled={!extra.trim()} onClick={() => { setLines([...lines, extra.trim()]); setExtra(""); }}><Plus /> Ajouter</Button>
            </div>
          </Field>
        </div>
      </Dialog>
    </>
  );
}
