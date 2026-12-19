import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ArrowUp, Bot, Check, CheckCircle2, Clock, Plus, Settings2, ShieldCheck, Sparkles, Wrench, X, XCircle } from "lucide-react";
import { api } from "@/api/client";
import { useCan } from "@/stores/session";
import { MiniMarkdown } from "@/components/MiniMarkdown";
import { Badge, Button, Card, EmptyState, Field, Input, PageHeader, Select, Skeleton, SwitchField, Textarea } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";
import { cn, formatDateTime } from "@/utils/format";

interface ToolRef { name: string; label: string; mutating: boolean }
interface Agent {
  id: string; code: string; name: string; description: string | null; role: string; icon: string | null; status: string; is_system: boolean;
  usable: boolean; unavailable_reason: string | null; tools: ToolRef[]; usage: { credits_this_month: number; messages_today: number };
  monthly_credit_quota: number | null; user_daily_message_quota: number | null;
  system_prompt?: string; context?: string | null; model?: string | null; provider_id?: string | null; required_permissions?: string[];
  allowed_roles?: string[]; sources?: { folder_ids?: string[]; document_type_ids?: string[]; tags?: string[] }; tool_names?: string[];
}
interface PendingAction { id: string; tool: string; label: string; args: Record<string, unknown>; status: "pending" | "done" | "rejected" | "failed"; result?: Record<string, unknown>; error?: string }
interface Msg { id: string; role: "user" | "assistant"; content: string; created_at: string;
  meta: { actions?: { tool: string; error?: string }[]; pending_actions?: PendingAction[]; credits?: number } }
interface Conv { id: string; title: string; updated_at: string }

export default function AgentsPage() {
  const can = useCan();
  const admin = can("prompt:administer");
  const [params] = useSearchParams();
  const q = useQuery({ queryKey: ["agents"], queryFn: () => api<Agent[]>("/agents") });
  const [selected, setSelected] = useState<string | null>(null);
  const [config, setConfig] = useState<Agent | "new" | null>(null);
  const agents = q.data ?? [];
  useEffect(() => {
    if (selected || !agents.length) return;
    const wanted = params.get("agent");
    setSelected((agents.find((a) => a.code === wanted) ?? agents.find((a) => a.usable) ?? agents[0]).id);
  }, [agents, params, selected]);
  const current = agents.find((a) => a.id === selected);
  const preset = params.get("project") && current?.code === params.get("agent")
    ? `Analyse le projet ${params.get("project")} : retards, risques, dépendances et prévision, puis propose un plan d'action et un reporting direction.` : "";

  return (
    <div className="space-y-4">
      <PageHeader title="Agents IA" description="Des assistants spécialisés qui travaillent avec vos droits. Toute action qui modifie des données vous est proposée avant exécution."
                  actions={admin && <Button variant="outline" onClick={() => setConfig("new")}><Plus /> Nouvel agent</Button>} />
      {q.isLoading ? <Skeleton className="h-64" /> : (
        <div className="grid gap-4 lg:grid-cols-[300px_1fr]">
          <div className="space-y-2">
            {agents.map((a) => (
              <button key={a.id} onClick={() => setSelected(a.id)} data-testid={`agent-${a.code}`}
                      className={cn("flex w-full items-start gap-3 rounded-lg border p-3 text-left transition-colors", a.id === selected ? "border-primary bg-primary/5" : "bg-card hover:bg-muted/50", !a.usable && "opacity-60")}>
                <div className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary"><Bot className="size-5" /></div>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">{a.name}</p>
                  <p className="truncate text-xs text-muted-foreground">{a.role}</p>
                  {!a.usable && <p className="text-[11px] text-warning">{a.unavailable_reason}</p>}
                </div>
                {admin && <span role="button" tabIndex={0} aria-label={`Configurer ${a.name}`} className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
                                onClick={(e) => { e.stopPropagation(); setConfig(a); }} onKeyDown={(e) => { if (e.key === "Enter") { e.stopPropagation(); setConfig(a); } }}><Settings2 className="size-4" /></span>}
              </button>
            ))}
          </div>
          {current ? <Chat key={current.id} agent={current} preset={preset} /> : <EmptyState icon={Bot} title="Aucun agent" />}
        </div>
      )}
      {config && <AgentDialog agent={config === "new" ? null : config} onClose={() => setConfig(null)} />}
    </div>
  );
}

function Chat({ agent, preset }: { agent: Agent; preset: string }) {
  const qc = useQueryClient();
  const convs = useQuery({ queryKey: ["agents", agent.id, "conversations"], queryFn: () => api<Conv[]>(`/agents/${agent.id}/conversations`) });
  const [convId, setConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Msg[]>([]);
  const [text, setText] = useState(preset);
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [messages.length, busy]);
  const open = async (id: string | null) => {
    setConvId(id);
    setMessages(id ? (await api<{ messages: Msg[] }>(`/agents/${agent.id}/conversations/${id}`)).messages : []);
  };
  const send = async () => {
    const message = text.trim();
    if (!message || busy) return;
    setBusy(true);
    setText("");
    setMessages((m) => [...m, { id: `tmp-${Date.now()}`, role: "user", content: message, created_at: new Date().toISOString(), meta: {} }]);
    try {
      const r = await api<{ conversation: Conv; message: Msg }>(`/agents/${agent.id}/ask`, { method: "POST", body: { message, conversation_id: convId } });
      setConvId(r.conversation.id);
      setMessages((m) => [...m, r.message]);
      qc.invalidateQueries({ queryKey: ["agents"] });
    } catch (e) {
      toast.error((e as Error).message);
      setMessages((m) => m.slice(0, -1));
      setText(message);
    } finally { setBusy(false); }
  };
  const resolve = async (msg: Msg, action: PendingAction, approve: boolean) => {
    try {
      const out = await api<PendingAction>(`/agents/${agent.id}/messages/${msg.id}/actions/${action.id}`, { method: "POST", body: { approve } });
      setMessages((ms) => ms.map((m) => m.id !== msg.id ? m : { ...m, meta: { ...m.meta, pending_actions: m.meta.pending_actions?.map((a) => a.id === action.id ? out : a) } }));
      if (out.status === "done") toast.success("Action exécutée");
      else if (out.status === "failed") toast.error(out.error ?? "Échec");
    } catch (e) { toast.error((e as Error).message); }
  };
  return (
    <Card className="flex h-[calc(100vh-13rem)] min-h-[480px] flex-col overflow-hidden">
      <div className="flex flex-wrap items-center gap-2 border-b px-4 py-3">
        <div className="min-w-0 flex-1">
          <p className="font-medium">{agent.name} <span className="text-xs font-normal text-muted-foreground">· {agent.role}</span></p>
          <p className="truncate text-xs text-muted-foreground">{agent.description}</p>
        </div>
        <Select aria-label="Conversations" className="h-8 w-52 text-xs" value={convId ?? ""} onChange={(e) => open(e.target.value || null)}>
          <option value="">Nouvelle conversation</option>
          {(convs.data ?? []).map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
        </Select>
      </div>
      <div className="flex flex-wrap gap-1 border-b px-4 py-2">
        {agent.tools.map((t) => <Badge key={t.name} tone={t.mutating ? "amber" : "outline"} title={t.mutating ? "Soumis à votre confirmation" : undefined}><Wrench className="size-3" /> {t.label}</Badge>)}
      </div>
      <div className="flex-1 space-y-4 overflow-y-auto p-4">
        {messages.length === 0 && !busy && (
          <div className="flex h-full flex-col items-center justify-center text-center text-sm text-muted-foreground">
            <Sparkles className="mb-2 size-8 text-primary" />
            <p className="max-w-md">{agent.description}</p>
            {!agent.usable && <p className="mt-2 text-warning">{agent.unavailable_reason}</p>}
          </div>
        )}
        {messages.map((m) => (
          <div key={m.id} className={cn("flex", m.role === "user" ? "justify-end" : "justify-start")}>
            <div className={cn("max-w-[85%] space-y-2 rounded-xl px-3.5 py-2.5 text-sm", m.role === "user" ? "bg-primary text-primary-foreground" : "bg-muted")}>
              {m.role === "assistant" ? <MiniMarkdown text={m.content} /> : <p className="whitespace-pre-wrap">{m.content}</p>}
              {(m.meta.actions?.length ?? 0) > 0 && (
                <p className="text-[11px] opacity-70">Outils utilisés : {m.meta.actions!.map((a) => a.tool + (a.error ? " (erreur)" : "")).join(", ")}</p>
              )}
              {m.meta.pending_actions?.map((a) => (
                <div key={a.id} className="rounded-lg border bg-card p-2.5 text-foreground" data-testid="pending-action">
                  <p className="flex items-center gap-1.5 text-xs font-medium"><ShieldCheck className="size-3.5 text-primary" /> Action proposée : {a.label}</p>
                  <pre className="mt-1 max-h-32 overflow-auto whitespace-pre-wrap rounded bg-muted/60 p-1.5 text-[11px]">{JSON.stringify(a.args, null, 2)}</pre>
                  {a.status === "pending" ? (
                    <div className="mt-2 flex gap-2">
                      <Button size="sm" onClick={() => resolve(m, a, true)}><Check /> Confirmer</Button>
                      <Button size="sm" variant="outline" onClick={() => resolve(m, a, false)}><X /> Refuser</Button>
                    </div>
                  ) : (
                    <p className={cn("mt-1.5 flex items-center gap-1 text-xs", a.status === "done" ? "text-success" : a.status === "failed" ? "text-destructive" : "text-muted-foreground")}>
                      {a.status === "done" ? <CheckCircle2 className="size-3.5" /> : a.status === "failed" ? <XCircle className="size-3.5" /> : <X className="size-3.5" />}
                      {a.status === "done" ? "Exécutée" : a.status === "failed" ? `Échec : ${a.error}` : "Refusée"}
                      {typeof a.result?.link === "string" && <a className="ml-1 underline" href={a.result.link}>ouvrir</a>}
                    </p>
                  )}
                </div>
              ))}
              <p className="text-[10px] opacity-60">{formatDateTime(m.created_at)}</p>
            </div>
          </div>
        ))}
        {busy && <div className="flex items-center gap-2 text-sm text-muted-foreground"><Clock className="size-4 animate-pulse" /> {agent.name} réfléchit…</div>}
        <div ref={end} />
      </div>
      <div className="border-t p-3">
        <div className="flex items-end gap-2 rounded-xl border bg-background p-2">
          <Textarea rows={2} className="min-h-0 resize-none border-0 shadow-none focus-visible:ring-0" placeholder={`Écrire à ${agent.name}…`} value={text}
                    disabled={!agent.usable} onChange={(e) => setText(e.target.value)}
                    onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} />
          <Button size="icon" aria-label="Envoyer" disabled={!text.trim() || busy || !agent.usable} onClick={send}><ArrowUp /></Button>
        </div>
        <p className="mt-1.5 text-[11px] text-muted-foreground">
          {agent.user_daily_message_quota != null && `${agent.usage.messages_today}/${agent.user_daily_message_quota} messages aujourd'hui · `}
          L'agent peut se tromper : vérifiez les informations importantes.
        </p>
      </div>
    </Card>
  );
}

function AgentDialog({ agent, onClose }: { agent: Agent | null; onClose: () => void }) {
  const qc = useQueryClient();
  const tools = useQuery({ queryKey: ["agents", "tools"], queryFn: () => api<{ name: string; label: string; description: string; mutating: boolean; module: string | null }[]>("/agents/tools") });
  const providers = useQuery({ queryKey: ["ai-providers"], queryFn: () => api<{ id: string; name: string; default_model: string }[]>("/ai/providers") });
  const types = useQuery({ queryKey: ["document-types"], queryFn: () => api<{ id: string; name: string }[]>("/document-types") });
  const [f, setF] = useState({
    code: agent?.code ?? "", name: agent?.name ?? "", description: agent?.description ?? "", role: agent?.role ?? "",
    system_prompt: agent?.system_prompt ?? "", context: agent?.context ?? "", provider_id: agent?.provider_id ?? "", model: agent?.model ?? "",
    tools: agent?.tool_names ?? [], document_type_ids: agent?.sources?.document_type_ids ?? [], tags: (agent?.sources?.tags ?? []).join(", "),
    monthly_credit_quota: agent?.monthly_credit_quota ?? "", user_daily_message_quota: agent?.user_daily_message_quota ?? "",
    active: (agent?.status ?? "active") === "active", required_permissions: (agent?.required_permissions ?? []).join(", "),
  });
  const set = (k: keyof typeof f, v: unknown) => setF((x) => ({ ...x, [k]: v }));
  const toggle = (k: "tools" | "document_type_ids", v: string) => setF((x) => ({ ...x, [k]: x[k].includes(v) ? x[k].filter((y) => y !== v) : [...x[k], v] }));
  const list = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);
  const providerList = useMemo(() => (Array.isArray(providers.data) ? providers.data : []), [providers.data]);
  const save = async () => {
    const body = { code: agent ? undefined : f.code, name: f.name, description: f.description || null, role: f.role, system_prompt: f.system_prompt,
      context: f.context || null, provider_id: f.provider_id || null, model: f.model || null, tools: f.tools,
      sources: { document_type_ids: f.document_type_ids, tags: list(f.tags), folder_ids: agent?.sources?.folder_ids ?? [] },
      required_permissions: list(f.required_permissions), allowed_roles: agent?.allowed_roles ?? [],
      monthly_credit_quota: f.monthly_credit_quota === "" ? null : Number(f.monthly_credit_quota),
      user_daily_message_quota: f.user_daily_message_quota === "" ? null : Number(f.user_daily_message_quota), status: f.active ? "active" : "disabled" };
    try {
      await api(agent ? `/agents/${agent.id}` : "/agents", { method: agent ? "PUT" : "POST", body });
      toast.success("Agent enregistré");
      qc.invalidateQueries({ queryKey: ["agents"] });
      onClose();
    } catch (e) { toast.error((e as Error).message); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} size="lg" title={agent ? `Configurer ${agent.name}` : "Nouvel agent"}
            description={agent?.is_system ? "Agent système : il peut être adapté ou désactivé, pas supprimé." : undefined}
            footer={<><Button variant="outline" onClick={onClose}>Annuler</Button><Button disabled={!f.name || !f.role || f.system_prompt.length < 10 || (!agent && f.code.length < 2)} onClick={save}>Enregistrer</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Nom"><Input value={f.name} onChange={(e) => set("name", e.target.value)} /></Field>
        <Field label="Identifiant (Agent ID)" hint={agent ? "Non modifiable" : "minuscules, chiffres et _"}><Input value={f.code} disabled={!!agent} onChange={(e) => set("code", e.target.value.toLowerCase().replace(/[^a-z0-9_]/g, ""))} /></Field>
        <Field label="Rôle"><Input value={f.role} onChange={(e) => set("role", e.target.value)} /></Field>
        <div className="flex items-end"><SwitchField checked={f.active} onChange={(v) => set("active", v)} label="Agent actif" /></div>
        <div className="sm:col-span-2"><Field label="Description"><Input value={f.description} onChange={(e) => set("description", e.target.value)} /></Field></div>
        <div className="sm:col-span-2"><Field label="Prompt système"><Textarea rows={4} value={f.system_prompt} onChange={(e) => set("system_prompt", e.target.value)} /></Field></div>
        <div className="sm:col-span-2"><Field label="Contexte de l'organisation (facultatif)" hint="Conventions, glossaire, priorités… ajoutés à chaque échange."><Textarea rows={2} value={f.context} onChange={(e) => set("context", e.target.value)} /></Field></div>
        <Field label="Fournisseur IA"><Select value={f.provider_id} onChange={(e) => set("provider_id", e.target.value)}><option value="">Fournisseur par défaut</option>{providerList.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select></Field>
        <Field label="Modèle (facultatif)"><Input value={f.model} onChange={(e) => set("model", e.target.value)} placeholder="Modèle par défaut du fournisseur" /></Field>
        <Field label="Quota mensuel (crédits, organisation)"><Input type="number" min={0} value={f.monthly_credit_quota} onChange={(e) => set("monthly_credit_quota", e.target.value)} placeholder="Illimité" /></Field>
        <Field label="Messages par utilisateur et par jour"><Input type="number" min={0} value={f.user_daily_message_quota} onChange={(e) => set("user_daily_message_quota", e.target.value)} placeholder="Illimité" /></Field>
        <div className="sm:col-span-2"><Field label="Permissions requises pour l'utiliser" hint="Ex. project:read — séparées par des virgules ; vide = tous les utilisateurs de l'assistant IA"><Input value={f.required_permissions} onChange={(e) => set("required_permissions", e.target.value)} /></Field></div>
      </div>
      <div className="mt-4 space-y-2">
        <p className="text-sm font-medium">Outils autorisés</p>
        <div className="grid gap-1.5 sm:grid-cols-2">
          {(tools.data ?? []).map((t) => (
            <label key={t.name} className="flex items-start gap-2 rounded-md border p-2 text-xs">
              <input type="checkbox" className="mt-0.5 size-4 accent-[hsl(var(--primary))]" checked={f.tools.includes(t.name)} onChange={() => toggle("tools", t.name)} />
              <span><span className="font-medium">{t.label}</span>{t.mutating && <Badge tone="amber" className="ml-1">confirmation</Badge>}<br /><span className="text-muted-foreground">{t.description}</span></span>
            </label>
          ))}
        </div>
      </div>
      <div className="mt-4 space-y-2">
        <p className="text-sm font-medium">Sources documentaires</p>
        <p className="text-xs text-muted-foreground">Limite les documents que l'agent peut consulter (en plus des droits de l'utilisateur). Aucune sélection = tous les documents accessibles.</p>
        <div className="flex flex-wrap gap-1.5">
          {(types.data ?? []).map((t) => (
            <button key={t.id} type="button" onClick={() => toggle("document_type_ids", t.id)}
                    className={cn("rounded-full border px-2.5 py-1 text-xs", f.document_type_ids.includes(t.id) ? "border-primary bg-primary/10 text-primary" : "text-muted-foreground")}>{t.name}</button>
          ))}
        </div>
        <Field label="Tags (séparés par des virgules)"><Input value={f.tags} onChange={(e) => set("tags", e.target.value)} /></Field>
      </div>
    </Dialog>
  );
}
