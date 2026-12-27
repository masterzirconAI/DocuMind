/** Describe a filter in plain French: the AI proposes the criteria, the platform counts the documents you may see,
 * then you apply it or save it as a personal view. */
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Save, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { Button, Field, Input, Textarea } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";

interface Proposal { name: string; filters: Record<string, unknown>; total: number; sample: { id: string; title: string }[]; explanation: string }

export function FilterAssistDialog({ open, onClose, onApply }: { open: boolean; onClose: () => void; onApply: (filters: Record<string, unknown>) => void }) {
  const qc = useQueryClient();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [prop, setProp] = useState<Proposal | null>(null);
  const [name, setName] = useState("");
  const ask = async () => {
    setBusy("ask");
    try { const p = await api<Proposal>("/document-views/assist", { method: "POST", body: { request: text } }); setProp(p); setName(p.name); }
    catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  const save = async () => {
    if (!prop) return;
    setBusy("save");
    try {
      await api("/document-views", { method: "POST", body: { name, filters: prop.filters, scope: "personal", icon: "sparkles" } });
      qc.invalidateQueries({ queryKey: ["document-views"] });
      toast.success("Filtre enregistré dans vos vues");
      onApply(prop.filters); close();
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  const close = () => { setProp(null); setText(""); onClose(); };
  return (
    <Dialog open={open} onOpenChange={(o) => { if (!o) close(); }} title="Créer un filtre avec l'IA" size="lg"
            description="Décrivez les documents à retrouver ; le filtre ne montre que ce que vous avez le droit de voir."
            footer={prop ? <>
              <Button variant="outline" onClick={() => setProp(null)}>Reformuler</Button>
              <Button variant="outline" onClick={() => { onApply(prop.filters); close(); }}>Appliquer sans enregistrer</Button>
              <Button onClick={save} loading={busy === "save"} disabled={!name.trim()}><Save /> Enregistrer comme vue</Button>
            </> : <><Button variant="outline" onClick={close}>Annuler</Button><Button onClick={ask} loading={busy === "ask"} disabled={!text.trim()}><Sparkles /> Proposer</Button></>}>
      {!prop ? (
        <Textarea rows={4} value={text} onChange={(e) => setText(e.target.value)} autoFocus
                  placeholder="Ex. « les factures Atlas de plus de 1 000 € reçues depuis septembre » ou « mes contrats refusés ou en attente »" />
      ) : (
        <div className="space-y-4">
          {prop.explanation && <p className="text-sm">{prop.explanation}</p>}
          <p className="text-sm"><b>{prop.total}</b> document(s) correspondent aujourd'hui.</p>
          {prop.sample.length > 0 && <ul className="list-disc pl-5 text-sm text-muted-foreground">{prop.sample.map((d) => <li key={d.id}>{d.title}</li>)}</ul>}
          <Field label="Nom de la vue"><Input value={name} onChange={(e) => setName(e.target.value)} maxLength={120} /></Field>
        </div>
      )}
    </Dialog>
  );
}
