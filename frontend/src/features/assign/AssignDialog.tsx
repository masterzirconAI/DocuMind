/** Send a document, several documents or a binder to a person or an AI assistant — for validation, review or information. */
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, CheckCheck, Copy, Eye, Globe, Info, Save, UserRound } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { t } from "@/i18n";
import { useMembers } from "@/hooks/queries";
import { cn } from "@/utils/format";
import { Button, ChoiceCard, Field, Input, Select } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";

export interface AssignTarget { type: "document" | "binder"; ref: string; label: string }
interface Preset { id: string; name: string; purpose: string; assignee_kind: "human" | "ai"; assignee_user_id?: string | null; assignee_agent?: string | null; instructions?: string; scope: string }
interface SharingSettings { module_enabled: boolean; external_enabled: boolean; has_licence: boolean; can_share: boolean }
interface WfInstance { id: string; status: string; kind: string; current_state: string | null; definition_name: string; available_transitions: { key: string; name: string; to_name: string }[] }
interface AssignmentOut { id: string; status: string; decision: string | null; external_link?: string | null; ai_result?: { summary?: string; recommendation?: string; findings?: string[]; error?: string; by?: string; conversation_link?: string } | null }

const PURPOSES = [
  { value: "validation", label: "Validation", hint: "Approuver ou refuser, avec motif", icon: CheckCheck },
  { value: "review", label: "Revue", hint: "Relire et commenter", icon: Eye },
  { value: "information", label: "Pour information", hint: "Prendre connaissance", icon: Info },
] as const;
const REC: Record<string, string> = { approve: "Recommande d'approuver", reject: "Recommande de refuser", needs_info: "Informations à compléter", none: "Pas de recommandation" };

export function AssignDialog({ target, onClose }: { target: AssignTarget | null; onClose: () => void }) {
  const qc = useQueryClient();
  const members = useMembers();
  const agents = useQuery({ queryKey: ["victor", "delegations"], queryFn: () => api<{ agents: { code: string; name: string; role: string }[] }>("/victor/delegations"), enabled: !!target });
  const presets = useQuery({ queryKey: ["assign-presets"], queryFn: () => api<Preset[]>("/assignments/presets"), enabled: !!target });
  const [purpose, setPurpose] = useState<string>("validation");
  const [kind, setKind] = useState<"human" | "ai" | "external">("human");
  const [extName, setExtName] = useState("");
  const [extEmail, setExtEmail] = useState("");
  const [extDays, setExtDays] = useState("14");
  const [onApprove, setOnApprove] = useState("");
  const [onReject, setOnReject] = useState("");
  const [extLink, setExtLink] = useState<string | null>(null);
  const sharing = useQuery({ queryKey: ["sharing-settings"], queryFn: () => api<SharingSettings>("/shares/settings"), enabled: !!target });
  const singleDoc = target?.type === "document" && !target.ref.includes(",") ? target.ref : null;
  const instances = useQuery({ queryKey: ["doc-workflows", singleDoc], enabled: !!singleDoc && kind === "external",
                               queryFn: () => api<WfInstance[]>(`/documents/${singleDoc}/workflows`) });
  const running = (instances.data ?? []).find((i) => i.status === "running" && i.kind === "state_machine");
  const extReady = !!sharing.data?.module_enabled && !!sharing.data?.external_enabled && !!sharing.data?.has_licence && !!sharing.data?.can_share;
  const extWhy = !sharing.data?.module_enabled ? t("Module « Partage externe » non activé par le Pilote")
    : !sharing.data?.external_enabled ? t("Partage externe non activé par l'administrateur") : !sharing.data?.has_licence ? t("Pas de licence de partage externe")
    : !sharing.data?.can_share ? t("Droit de partage non accordé") : "";
  const [user, setUser] = useState("");
  const [agent, setAgent] = useState("victor");
  const [instructions, setInstructions] = useState("");
  const [due, setDue] = useState("");
  const [preset, setPreset] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<AssignmentOut | null>(null);
  useEffect(() => { if (target) { setResult(null); setPreset(null); setExtLink(null); } }, [target]);

  const apply = (p: Preset) => {
    setPreset(p.name); setPurpose(p.purpose); setKind(p.assignee_kind);
    if (p.assignee_user_id) setUser(p.assignee_user_id);
    if (p.assignee_agent) setAgent(p.assignee_agent);
    setInstructions(p.instructions ?? "");
  };
  const send = async () => {
    if (!target) return;
    setBusy(true);
    try {
      const out = await api<AssignmentOut>("/assignments", { method: "POST", body: {
        purpose, target_type: target.type, target_ref: target.ref, assignee_kind: kind,
        assignee_user_id: kind === "human" ? user : null, assignee_agent: kind === "ai" ? agent : null,
        instructions: instructions || null, due_at: due ? new Date(due).toISOString() : null, preset,
        ...(kind === "external" ? { external_name: extName, external_email: extEmail, expires_in_days: Number(extDays) || 14,
                                    approve_transition: purpose === "validation" && onApprove ? onApprove : null,
                                    reject_transition: purpose === "validation" && onReject ? onReject : null } : {}),
      } });
      qc.invalidateQueries({ queryKey: ["assignments"] });
      qc.invalidateQueries({ queryKey: ["doc-history"] });
      if (kind === "ai") setResult(out);
      else if (kind === "external" && out.external_link) { setExtLink(out.external_link); toast.success(t("Lien personnel créé")); }
      else { toast.success(kind === "external" ? t("Invitation envoyée par e-mail") : t("Assignation envoyée")); onClose(); }
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  const savePreset = async () => {
    const name = window.prompt(t("Nom du routage (ex. Revue IA des factures)"));
    if (!name) return;
    try {
      await api("/assignments/presets", { method: "POST", body: { name, purpose, assignee_kind: kind, assignee_user_id: kind === "human" ? user : null,
        assignee_agent: kind === "ai" ? agent : null, instructions, scope: "user" } });
      qc.invalidateQueries({ queryKey: ["assign-presets"] });
      toast.success(t("Routage enregistré"));
    } catch (e) { toast.error((e as Error).message); }
  };

  return (
    <Dialog open={!!target} onOpenChange={(o: boolean) => { if (!o) onClose(); }} title={t("Assigner")} size="lg"
            description={target ? `${target.type === "binder" ? t("Classeur") : t("Document(s)")} : ${target.label}` : undefined}
            footer={result || extLink ? <Button onClick={onClose}>{t("Fermer")}</Button> : <>
              {kind !== "external" && <Button variant="ghost" onClick={savePreset} disabled={kind === "human" && !user}><Save className="size-4" /> {t("Enregistrer comme routage")}</Button>}
              <Button variant="outline" onClick={onClose}>{t("Annuler")}</Button>
              <Button onClick={send} loading={busy} data-testid="assign-send"
                      disabled={(kind === "human" && !user) || (kind === "external" && (!extReady || !extName.trim() || !extEmail.includes("@")))}>
                {kind === "ai" ? t("Lancer l'analyse") : t("Envoyer")}</Button>
            </>}>
      {extLink ? (
        <div className="space-y-3 text-sm">
          <p>{t("L'e-mail n'est pas configuré : transmettez ce lien personnel à")} <b>{extName}</b>.</p>
          <div className="flex gap-2"><Input readOnly value={extLink} onFocus={(e) => e.target.select()} />
            <Button variant="outline" onClick={() => { void navigator.clipboard?.writeText(extLink); toast.success(t("Lien copié")); }}><Copy className="size-4" /></Button></div>
          <p className="text-xs text-muted-foreground">{t("Chaque ouverture, commentaire et réponse est tracé sur l'assignation (date, adresse IP).")}</p>
        </div>
      ) : result ? (
        <div className="space-y-3 text-sm" data-testid="assign-ai-result">
          {result.ai_result?.error ? <p className="text-destructive">{result.ai_result.error}</p> : <>
            <div className="flex items-center gap-2 font-semibold"><Bot className="size-4 text-primary" /> {result.ai_result?.by ?? "Victor"}
              {result.ai_result?.recommendation && <span className="rounded-md bg-primary/10 px-2 py-0.5 text-xs text-primary">{t(REC[result.ai_result.recommendation] ?? result.ai_result.recommendation)}</span>}</div>
            <p className="whitespace-pre-wrap">{result.ai_result?.summary}</p>
            {!!result.ai_result?.findings?.length && <ul className="list-disc pl-5 text-muted-foreground">{result.ai_result.findings.map((f, i) => <li key={i}>{f}</li>)}</ul>}
            {result.ai_result?.conversation_link && <a className="text-primary hover:underline" href={result.ai_result.conversation_link}>{t("Voir l'échange avec l'agent")}</a>}
            <p className="text-xs text-muted-foreground">{t("L'IA recommande ; la décision finale reste humaine. Le résultat est dans l'historique du document.")}</p>
          </>}
        </div>
      ) : (
        <div className="space-y-4">
          {!!presets.data?.length && (
            <div className="flex flex-wrap gap-2">
              <span className="text-xs text-muted-foreground">{t("Routages :")}</span>
              {presets.data.map((p) => (
                <button key={p.id} type="button" onClick={() => apply(p)}
                        className={cn("rounded-full border px-2.5 py-0.5 text-xs", preset === p.name ? "border-primary bg-primary/10 text-primary" : "hover:bg-muted")}>{p.name}</button>))}
            </div>
          )}
          <div className="grid gap-2 sm:grid-cols-3">
            {PURPOSES.map((x) => <ChoiceCard key={x.value} checked={purpose === x.value} onChange={() => setPurpose(x.value)} icon={x.icon} title={t(x.label)} description={t(x.hint)} />)}
          </div>
          <div className="grid gap-2 sm:grid-cols-3">
            <ChoiceCard checked={kind === "human"} onChange={() => setKind("human")} icon={UserRound} title={t("Une personne")} description={t("Notifiée, elle répond depuis « Assignés à moi »")} />
            <ChoiceCard checked={kind === "external"} onChange={() => setKind("external")} icon={Globe} title={t("Une personne externe")}
                        description={extReady ? t("Sans compte : lien personnel pour lire, commenter et répondre") : extWhy} disabled={!extReady} />
            <ChoiceCard checked={kind === "ai"} onChange={() => setKind("ai")} icon={Bot} title={t("Un assistant IA")} description={t("Analyse immédiate : synthèse, constats, recommandation")} />
          </div>
          {kind === "external" && (
            <div className="grid gap-4 rounded-xl border bg-muted/30 p-4 sm:grid-cols-2">
              <Field label={t("Nom")} required><Input value={extName} onChange={(e) => setExtName(e.target.value)} placeholder="Cabinet Martin" /></Field>
              <Field label={t("E-mail")} required><Input type="email" value={extEmail} onChange={(e) => setExtEmail(e.target.value)} placeholder="contact@exemple.fr" /></Field>
              <Field label={t("Lien valable (jours)")}><Input type="number" min={1} max={90} value={extDays} onChange={(e) => setExtDays(e.target.value)} /></Field>
              {purpose === "validation" && singleDoc && (running ? (
                <>
                  <p className="text-xs text-muted-foreground sm:col-span-2">{t("Étape en cours :")} <b>{running.definition_name}</b> — {t("la réponse de la personne passera l'étape à votre nom.")}</p>
                  <Field label={t("Si validé, passer")}><Select value={onApprove} onChange={(e) => setOnApprove(e.target.value)}>
                    <option value="">{t("Ne rien faire")}</option>{running.available_transitions.map((x) => <option key={x.key} value={x.key}>{x.name} → {x.to_name}</option>)}</Select></Field>
                  <Field label={t("Si refusé, passer")}><Select value={onReject} onChange={(e) => setOnReject(e.target.value)}>
                    <option value="">{t("Ne rien faire")}</option>{running.available_transitions.map((x) => <option key={x.key} value={x.key}>{x.name} → {x.to_name}</option>)}</Select></Field>
                </>
              ) : <p className="text-xs text-muted-foreground sm:col-span-2">{t("Aucun workflow à états en cours sur ce document : la réponse sera enregistrée sans passer d'étape.")}</p>)}
            </div>
          )}
          <div className="grid gap-4 sm:grid-cols-2">
            {kind === "external" ? null : kind === "human" ? (
              <Field label={t("Personne")} required>
                <Select value={user} onChange={(e) => setUser(e.target.value)} data-testid="assign-user">
                  <option value="">{t("Choisir…")}</option>
                  {(members.data ?? []).filter((m) => m.status === "active").map((m) => <option key={m.user.id} value={m.user.id}>{m.user.full_name} — {m.user.email}</option>)}
                </Select>
              </Field>
            ) : (
              <Field label={t("Assistant")}>
                <Select value={agent} onChange={(e) => setAgent(e.target.value)}>
                  <option value="victor">{t("Victor (contrôle documentaire)")}</option>
                  {(agents.data?.agents ?? []).map((a) => <option key={a.code} value={a.code}>{a.name} — {a.role}</option>)}
                </Select>
              </Field>
            )}
            <Field label={t("Échéance")} optional><Input type="date" value={due} onChange={(e) => setDue(e.target.value)} /></Field>
          </div>
          <Field label={t("Consignes")} optional>
            <textarea value={instructions} onChange={(e) => setInstructions(e.target.value)} rows={3} maxLength={4000}
                      placeholder={t("Ex. vérifier le montant, l'échéance et la présence du bon de commande")}
                      className="w-full rounded-xl border bg-background px-3 py-2 text-sm focus-visible:border-primary focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-primary/10" />
          </Field>
        </div>
      )}
    </Dialog>
  );
}
