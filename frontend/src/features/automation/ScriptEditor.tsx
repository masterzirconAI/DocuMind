import { useState } from "react";
import { Play, Sparkles, Wand2 } from "lucide-react";
import { api } from "@/api/client";
import { Badge, Button, Textarea } from "@/components/ui/primitives";
import { toast } from "sonner";

type TestResult = { ok: boolean; error?: string; result?: { meta: Record<string, unknown>; tags_added: string[]; tags_removed: string[]; title: string | null; notify: string[] } };

export const SCRIPT_HELP = `Variables : title, type, status, tags, meta["champ"], text, created
Fonctions : len, lower, upper, strip, contains, startswith, endswith, regex(motif, texte), number(texte),
            days_between(d1, d2), add_days(d, n), today(), round, min, max
Effets : meta["champ"] = valeur · tags.add("x") · tags.discard("x") · title = "…" · notify("message") · stop()`;

/** Restricted script editor: AI generation (from a description or pasted C#), dry run on a document. */
export function ScriptEditor({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const [ask, setAsk] = useState("");
  const [busy, setBusy] = useState(false);
  const [explain, setExplain] = useState<string | null>(null);
  const [test, setTest] = useState<TestResult | null>(null);
  const [docId, setDocId] = useState("");

  const generate = async () => {
    setBusy(true);
    try {
      const r = await api<{ valid: boolean; draft: { script: string }; error?: string; explanation?: string }>("/automation/assist", { method: "POST", body: { kind: "script", request: ask } });
      onChange(r.draft.script ?? "");
      setExplain(r.valid ? r.explanation ?? null : `À corriger : ${r.error}`);
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  const run = async () => {
    try { setTest(await api<TestResult>("/automation/script/test", { method: "POST", body: { script: value, document_id: docId.trim() || null } })); }
    catch (e) { toast.error((e as Error).message); }
  };

  return (
    <div className="space-y-2">
      <div className="flex gap-2">
        <Textarea rows={2} className="text-sm" placeholder="Décrivez le traitement, ou collez du code C# à convertir (ex. : si le montant dépasse 5 000 €, ajouter le tag « direction » et prévenir le propriétaire)" value={ask} onChange={(e) => setAsk(e.target.value)} />
        <Button variant="outline" onClick={generate} disabled={busy || ask.trim().length < 5}>{busy ? <Sparkles className="animate-pulse" /> : <Wand2 />} Générer avec l'IA</Button>
      </div>
      {explain && <p className="text-xs text-muted-foreground">{explain}</p>}
      <Textarea rows={8} spellCheck={false} className="font-mono text-xs leading-5" value={value} onChange={(e) => onChange(e.target.value)} placeholder={'if number(meta.get("amount_incl_tax", 0)) > 5000:\n    tags.add("validation-direction")\n    notify("Facture importante : " + title)'} />
      <details className="text-xs text-muted-foreground"><summary className="cursor-pointer">Langage du script (exécuté dans un bac à sable, sans accès au système)</summary><pre className="mt-1 whitespace-pre-wrap">{SCRIPT_HELP}</pre></details>
      <div className="flex flex-wrap items-center gap-2">
        <input className="h-8 w-80 rounded-md border bg-background px-2 text-xs" placeholder="ID d'un document pour tester (facultatif)" value={docId} onChange={(e) => setDocId(e.target.value)} />
        <Button size="sm" variant="ghost" onClick={run} disabled={!value.trim()}><Play /> Tester sans rien modifier</Button>
      </div>
      {test && (test.ok ? (
        <div className="rounded-md border bg-muted/40 p-2 text-xs">
          <Badge tone="green">Script valide</Badge>
          {test.result && <ul className="mt-1 space-y-0.5">
            {Object.keys(test.result.meta).length > 0 && <li>Métadonnées : {Object.entries(test.result.meta).map(([k, v]) => `${k} = ${String(v)}`).join(" · ")}</li>}
            {test.result.tags_added.length > 0 && <li>Tags ajoutés : {test.result.tags_added.join(", ")}</li>}
            {test.result.tags_removed.length > 0 && <li>Tags retirés : {test.result.tags_removed.join(", ")}</li>}
            {test.result.title && <li>Titre : {test.result.title}</li>}
            {test.result.notify.length > 0 && <li>Notifications : {test.result.notify.join(" · ")}</li>}
            {!Object.keys(test.result.meta).length && !test.result.tags_added.length && !test.result.tags_removed.length && !test.result.title && !test.result.notify.length && <li>Aucun effet sur ce document.</li>}
          </ul>}
        </div>) : <div className="rounded-md border border-rose-300 bg-rose-50 p-2 text-xs text-rose-700 dark:bg-rose-950/30">{test.error}</div>)}
    </div>
  );
}
