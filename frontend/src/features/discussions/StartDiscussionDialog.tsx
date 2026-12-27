import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { X } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { useMembers } from "@/hooks/queries";
import { useSessionStore } from "@/stores/session";
import { Button, Field, Input, Select, Textarea } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";

export interface DiscussionTarget { type: "document" | "binder"; ref: string; label: string }

/** Start a forum discussion on a document, several documents or a binder, with the people tagged. */
export function StartDiscussionDialog({ target, onClose }: { target: DiscussionTarget | null; onClose: () => void }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const me = useSessionStore((s) => s.session?.user.id);
  const { data: members = [] } = useMembers();
  const [title, setTitle] = useState("");
  const [people, setPeople] = useState<string[]>([]);
  const [pick, setPick] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (target) { setTitle(target.label.slice(0, 120)); setPeople([]); setMessage(""); } }, [target]);
  const name = (id: string) => members.find((m) => m.user.id === id)?.user.full_name ?? id;
  const start = async () => {
    if (!target) return;
    setBusy(true);
    try {
      const d = await api<{ id: string }>("/discussions", { method: "POST", body: { target_type: target.type, target_ref: target.ref, title, participants: people, message: message || null } });
      qc.invalidateQueries({ queryKey: ["discussions"] });
      toast.success("Discussion lancée");
      onClose();
      navigate(`/discussions?id=${d.id}`);
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Dialog open={!!target} onOpenChange={(o) => { if (!o) onClose(); }} title="Lancer une discussion" size="lg"
            description={target ? `${target.type === "binder" ? "Classeur" : "Document(s)"} : ${target.label}` : undefined}
            footer={<><Button variant="outline" onClick={onClose}>Annuler</Button>
              <Button onClick={start} loading={busy} disabled={!title.trim() || people.length === 0}>Lancer la discussion</Button></>}>
      <div className="space-y-4">
        <Field label="Sujet" required><Input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} /></Field>
        <Field label="Participants" required hint="Chaque personne doit pouvoir ouvrir les documents. Vous seul pourrez clôturer la discussion.">
          <div className="flex gap-2">
            <Select value={pick} onChange={(e) => setPick(e.target.value)}>
              <option value="">Taguer une personne…</option>
              {members.filter((m) => m.status === "active" && m.user.id !== me && !people.includes(m.user.id))
                .map((m) => <option key={m.user.id} value={m.user.id}>{m.user.full_name} — {m.user.email}</option>)}
            </Select>
            <Button variant="outline" disabled={!pick} onClick={() => { setPeople([...people, pick]); setPick(""); }}>Ajouter</Button>
          </div>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {people.map((p) => <span key={p} className="inline-flex items-center gap-1 rounded-full bg-primary/10 px-2.5 py-0.5 text-xs text-primary">@{name(p)}
              <button type="button" aria-label={`Retirer ${name(p)}`} onClick={() => setPeople(people.filter((x) => x !== p))}><X className="size-3" /></button></span>)}
          </div>
        </Field>
        <Field label="Premier message" optional><Textarea rows={4} value={message} onChange={(e) => setMessage(e.target.value)} placeholder="Ce que vous voulez discuter…" /></Field>
      </div>
    </Dialog>
  );
}
