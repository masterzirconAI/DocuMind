import { LANGS } from "@/features/TranslationPanel";
import { useMemo, useRef, useState } from "react";
import { Circle, Flag, Link2, MousePointer2, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { useDocumentTypes } from "@/hooks/queries";
import { cn } from "@/utils/format";
import { Button, Field, Input, Select, SwitchField, Textarea } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";
import { AudiencePicker, type Audience } from "@/features/AudiencePicker";

export interface SMState {
  key: string; name: string; color: string; initial: boolean; final: boolean; outcome: "approved" | "rejected" | null;
  document_status: string | null; on_hold: boolean; x: number; y: number; mail_template: { subject: string; body: string } | null; translate_to?: string[];
  auto_assign?: { pool: Audience[]; strategy: "least_loaded" | "round_robin"; exclusive: boolean; max_open: number | null } | null;
}
export interface SMTransition {
  key: string; name: string; from: string; to: string; allowed: Audience[]; notify: Audience[];
  conditions: { field: string; op: string; value: unknown }[]; require_comment: boolean;
}
export interface SMDefinition {
  id?: string; name: string; description: string | null; is_active: boolean; kind: "state_machine";
  trigger: { mode: "manual" | "on_publish"; document_type_id: string | null; conditions: { field: string; op: string; value: unknown }[] };
  states: SMState[]; transitions: SMTransition[]; reject_document: boolean;
}

const W = 168, H = 60;
const COLORS = ["#64748b", "#3b82f6", "#8b5cf6", "#14b8a6", "#f59e0b", "#22c55e", "#ef4444"];
const OPS = { eq: "=", neq: "≠", gt: ">", gte: "≥", lt: "<", lte: "≤", contains: "contient" };
const DOC_STATUS = { "": "Inchangé", pending_validation: "À valider", published: "Publié", rejected: "Rejeté", archived: "Archivé" };
const slug = (s: string) => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "").slice(0, 50) || "etat";

export const newStateMachine = (): SMDefinition => ({
  name: "", description: null, is_active: true, kind: "state_machine", reject_document: true,
  trigger: { mode: "manual", document_type_id: null, conditions: [] },
  states: [
    { key: "brouillon", name: "Brouillon", color: "#64748b", initial: true, final: false, outcome: null, document_status: null, on_hold: false, x: 40, y: 140, mail_template: null },
    { key: "en_revue", name: "En revue", color: "#3b82f6", initial: false, final: false, outcome: null, document_status: null, on_hold: false, x: 300, y: 140, mail_template: null },
    { key: "approuve", name: "Approuvé", color: "#22c55e", initial: false, final: true, outcome: "approved", document_status: "published", on_hold: false, x: 560, y: 60, mail_template: null },
    { key: "refuse", name: "Refusé", color: "#ef4444", initial: false, final: true, outcome: "rejected", document_status: "rejected", on_hold: false, x: 560, y: 230, mail_template: null },
  ],
  transitions: [
    { key: "soumettre", name: "Soumettre", from: "brouillon", to: "en_revue", allowed: [], notify: [], conditions: [], require_comment: false },
    { key: "approuver", name: "Approuver", from: "en_revue", to: "approuve", allowed: [], notify: [], conditions: [], require_comment: false },
    { key: "refuser", name: "Refuser", from: "en_revue", to: "refuse", allowed: [], notify: [], conditions: [], require_comment: true },
  ],
});

/** Interactive designer: drag states, link them with transitions, set rules (who may act, conditions, comments, notifications). */
export function StateMachineDesigner({ initial, onClose, onSaved, onApply, applyLabel }: {
  initial: SMDefinition; onClose: () => void; onSaved: () => void;
  /** Smart Builder: hand the edited definition back instead of saving it to production. */
  onApply?: (def: SMDefinition) => void | Promise<void>; applyLabel?: string;
}) {
  const { data: types = [] } = useDocumentTypes();
  const [def, setDef] = useState<SMDefinition>(() => structuredClone(initial));
  const [tool, setTool] = useState<"select" | "link">("select");
  const [sel, setSel] = useState<{ kind: "state" | "transition"; key: string } | null>(null);
  const [linkFrom, setLinkFrom] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const drag = useRef<{ key: string; dx: number; dy: number } | null>(null);
  const svg = useRef<SVGSVGElement>(null);

  const state = (k: string) => def.states.find((s) => s.key === k);
  const selState = sel?.kind === "state" ? state(sel.key) : undefined;
  const selTr = sel?.kind === "transition" ? def.transitions.find((t) => t.key === sel.key) : undefined;
  const width = Math.max(760, ...def.states.map((s) => s.x + W + 40));
  const height = Math.max(340, ...def.states.map((s) => s.y + H + 40));
  const fields = useMemo(() => types.find((t) => t.id === def.trigger.document_type_id)?.fields ?? types.flatMap((t) => t.fields), [types, def.trigger.document_type_id]);

  const point = (e: React.PointerEvent) => {
    const r = svg.current!.getBoundingClientRect();
    const k = width / r.width; // the drawing is scaled to fit the available width
    return { x: (e.clientX - r.left) * k, y: (e.clientY - r.top) * k };
  };
  const patchState = (k: string, p: Partial<SMState>) => setDef((d) => ({
    ...d, states: d.states.map((s) => (s.key === k ? { ...s, ...p } : p.initial && s.key !== k ? { ...s, initial: false } : s)),
  }));
  const patchTr = (k: string, p: Partial<SMTransition>) => setDef((d) => ({ ...d, transitions: d.transitions.map((t) => (t.key === k ? { ...t, ...p } : t)) }));
  const uniqueKey = (base: string, taken: string[]) => { let k = slug(base), i = 2; while (taken.includes(k)) k = `${slug(base)}_${i++}`; return k; };

  const addState = () => {
    const key = uniqueKey("nouvel_etat", def.states.map((s) => s.key));
    setDef({ ...def, states: [...def.states, { key, name: "Nouvel état", color: COLORS[def.states.length % COLORS.length], initial: !def.states.length, final: false, outcome: null, document_status: null, on_hold: false, x: 60 + (def.states.length % 4) * 200, y: 40 + Math.floor(def.states.length / 4) * 110, mail_template: null }] });
    setSel({ kind: "state", key });
  };
  const clickState = (k: string) => {
    if (tool !== "link") return setSel({ kind: "state", key: k });
    if (!linkFrom) return setLinkFrom(k);
    if (linkFrom !== k) {
      const name = `Vers ${state(k)?.name}`;
      const key = uniqueKey(name, def.transitions.map((t) => t.key));
      setDef({ ...def, transitions: [...def.transitions, { key, name, from: linkFrom, to: k, allowed: [], notify: [], conditions: [], require_comment: !!state(k)?.on_hold || state(k)?.outcome === "rejected" }] });
      setSel({ kind: "transition", key });
    }
    setLinkFrom(null);
  };
  const remove = () => {
    if (!sel) return;
    if (sel.kind === "state") setDef({ ...def, states: def.states.filter((s) => s.key !== sel.key), transitions: def.transitions.filter((t) => t.from !== sel.key && t.to !== sel.key) });
    else setDef({ ...def, transitions: def.transitions.filter((t) => t.key !== sel.key) });
    setSel(null);
  };
  const renameStateKey = (old: string, name: string) => {
    patchState(old, { name });
  };

  const save = async () => {
    setBusy(true);
    if (onApply) {
      try { await onApply(structuredClone(def)); } finally { setBusy(false); }
      return;
    }
    try {
      const body = { ...def, trigger: { ...def.trigger, document_type_id: def.trigger.document_type_id || null }, steps: [] };
      await api(def.id ? `/workflows/definitions/${def.id}` : "/workflows/definitions", { method: def.id ? "PUT" : "POST", body });
      toast.success("Workflow enregistré");
      onSaved();
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };

  // edge geometry: from the border of one box to the border of the other, with a slight curve for back-and-forth links
  const edge = (t: SMTransition) => {
    const a = state(t.from), b = state(t.to);
    if (!a || !b) return null;
    const ax = a.x + W / 2, ay = a.y + H / 2, bx = b.x + W / 2, by = b.y + H / 2;
    const clip = (cx: number, cy: number, dx: number, dy: number) => {
      const s = Math.min(Math.abs((W / 2) / (dx || 1e-6)), Math.abs((H / 2) / (dy || 1e-6)));
      return [cx + dx * s, cy + dy * s];
    };
    const [sx, sy] = clip(ax, ay, bx - ax, by - ay);
    const [ex, ey] = clip(bx, by, ax - bx, ay - by);
    const back = def.transitions.some((o) => o.from === t.to && o.to === t.from);
    const mx = (sx + ex) / 2 + (back ? (ey - sy) * 0.15 : 0), my = (sy + ey) / 2 - (back ? (ex - sx) * 0.15 : 0);
    return { d: `M${sx},${sy} Q${mx},${my} ${ex},${ey}`, lx: (sx + 2 * mx + ex) / 4, ly: (sy + 2 * my + ey) / 4 };
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={def.id ? `Workflow « ${def.name} »` : "Nouveau workflow à états"} size="full"
            footer={<><Button variant="outline" onClick={onClose}>Annuler</Button><Button loading={busy} onClick={save} disabled={!def.name.trim()}>{applyLabel ?? "Enregistrer"}</Button></>}>
      <div className="grid gap-4 lg:grid-cols-[1fr_320px]">
        <div className="min-w-0 space-y-3">
          <div className="grid gap-3 md:grid-cols-[minmax(220px,1fr)_220px_220px]">
            <Input placeholder="Nom du workflow" value={def.name} onChange={(e) => setDef({ ...def, name: e.target.value })} />
            <Select value={def.trigger.mode} onChange={(e) => setDef({ ...def, trigger: { ...def.trigger, mode: e.target.value as "manual" | "on_publish" } })}>
              <option value="manual">Lancement manuel</option><option value="on_publish">Automatique à la publication</option></Select>
            <Select value={def.trigger.document_type_id ?? ""} onChange={(e) => setDef({ ...def, trigger: { ...def.trigger, document_type_id: e.target.value || null } })}>
              <option value="">Tous les types</option>{types.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</Select>
          </div>
          <div className="flex flex-wrap items-center gap-1 rounded-lg border bg-muted/30 p-1">
            <Button size="sm" variant={tool === "select" ? "secondary" : "ghost"} onClick={() => { setTool("select"); setLinkFrom(null); }}><MousePointer2 /> Sélection</Button>
            <Button size="sm" variant={tool === "link" ? "secondary" : "ghost"} onClick={() => setTool("link")}><Link2 /> Relier</Button>
            <Button size="sm" variant="ghost" onClick={addState}><Plus /> État</Button>
            {sel && <Button size="sm" variant="ghost" onClick={remove}><Trash2 /> Supprimer</Button>}
            <span className="ml-auto px-2 text-xs text-muted-foreground">
              {tool === "link" ? (linkFrom ? `Cliquez l'état d'arrivée (départ : ${state(linkFrom)?.name})` : "Cliquez l'état de départ") : "Glissez les états, cliquez pour modifier"}
            </span>
          </div>
          <div className="overflow-auto rounded-lg border bg-[radial-gradient(circle,hsl(var(--border))_1px,transparent_1px)] [background-size:16px_16px]">
            <svg ref={svg} viewBox={`0 0 ${width} ${height}`} className="block h-auto w-full touch-none select-none"
                 onPointerMove={(e) => {
                   if (!drag.current) return;
                   const p = point(e);
                   patchState(drag.current.key, { x: Math.max(0, Math.round((p.x - drag.current.dx) / 8) * 8), y: Math.max(0, Math.round((p.y - drag.current.dy) / 8) * 8) });
                 }}
                 onPointerUp={() => { drag.current = null; }} onPointerLeave={() => { drag.current = null; }}
                 onPointerDown={(e) => { if (e.target === svg.current) { setSel(null); setLinkFrom(null); } }}>
              <defs>
                <marker id="sm-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="hsl(var(--muted-foreground))" /></marker>
                <marker id="sm-arrow-sel" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="hsl(var(--primary))" /></marker>
              </defs>
              {def.transitions.map((t) => {
                const g = edge(t);
                if (!g) return null;
                const active = sel?.kind === "transition" && sel.key === t.key;
                return (
                  <g key={t.key} className="cursor-pointer" onPointerDown={(e) => { e.stopPropagation(); setSel({ kind: "transition", key: t.key }); }}>
                    <path d={g.d} fill="none" stroke="transparent" strokeWidth={14} />
                    <path d={g.d} fill="none" stroke={active ? "hsl(var(--primary))" : "hsl(var(--muted-foreground))"} strokeWidth={active ? 2.2 : 1.5} markerEnd={`url(#${active ? "sm-arrow-sel" : "sm-arrow"})`} />
                    <g transform={`translate(${g.lx},${g.ly})`}>
                      <rect x={-(t.name.length * 3.3 + 8)} y={-10} width={t.name.length * 6.6 + 16} height={20} rx={10} fill="hsl(var(--card))" stroke={active ? "hsl(var(--primary))" : "hsl(var(--border))"} />
                      <text textAnchor="middle" dy={4} fontSize={11} fill="hsl(var(--foreground))">{t.name}</text>
                    </g>
                  </g>);
              })}
              {def.states.map((s) => {
                const active = sel?.kind === "state" && sel.key === s.key;
                return (
                  <g key={s.key} transform={`translate(${s.x},${s.y})`} className={tool === "link" ? "cursor-crosshair" : "cursor-move"}
                     onPointerDown={(e) => { e.stopPropagation(); if (tool === "select") { const p = point(e); drag.current = { key: s.key, dx: p.x - s.x, dy: p.y - s.y }; } }}
                     onClick={() => clickState(s.key)}>
                    <rect width={W} height={H} rx={12} fill="hsl(var(--card))" stroke={active || linkFrom === s.key ? "hsl(var(--primary))" : "hsl(var(--border))"} strokeWidth={active || linkFrom === s.key ? 2.5 : 1.2} />
                    <rect width={6} height={H} rx={3} fill={s.color} />
                    {s.final && <rect x={3} y={3} width={W - 6} height={H - 6} rx={10} fill="none" stroke={s.color} strokeOpacity={0.5} />}
                    <text x={18} y={26} fontSize={13} fontWeight={600} fill="hsl(var(--foreground))">{s.name.length > 18 ? `${s.name.slice(0, 17)}…` : s.name}</text>
                    <text x={18} y={44} fontSize={10.5} fill="hsl(var(--muted-foreground))">
                      {[s.initial && "départ", s.final && (s.outcome === "approved" ? "fin · approuvé" : s.outcome === "rejected" ? "fin · refusé" : "fin"), s.on_hold && "attente (motif)"].filter(Boolean).join(" · ") || "étape"}
                    </text>
                  </g>);
              })}
            </svg>
          </div>
        </div>

        <div className="space-y-3 rounded-lg border p-4 text-sm">
          {!sel && <>
            <div className="font-semibold">Règles générales</div>
            <Field label="Description"><Textarea rows={3} value={def.description ?? ""} onChange={(e) => setDef({ ...def, description: e.target.value || null })} /></Field>
            <SwitchField checked={def.is_active} onChange={(v) => setDef({ ...def, is_active: v })} label="Actif" />
            <p className="text-xs text-muted-foreground">Un état de départ et au moins un état final sont nécessaires. Les transitions vers un état « refusé » ou « en attente » exigent un motif.</p>
          </>}
          {selState && <>
            <div className="flex items-center gap-2 font-semibold"><Circle className="size-3.5" style={{ color: selState.color }} /> État</div>
            <Field label="Nom"><Input value={selState.name} onChange={(e) => renameStateKey(selState.key, e.target.value)} /></Field>
            <div className="flex flex-wrap gap-1.5">{COLORS.map((c) => (
              <button key={c} onClick={() => patchState(selState.key, { color: c })} className={cn("size-6 rounded-full border-2", selState.color === c ? "border-foreground" : "border-transparent")} style={{ background: c }} aria-label={c} />))}</div>
            <SwitchField checked={selState.initial} onChange={(v) => patchState(selState.key, { initial: v })} label="État de départ" />
            <SwitchField checked={selState.final} onChange={(v) => patchState(selState.key, { final: v, on_hold: v ? false : selState.on_hold })} label="État final" />
            {selState.final && <Field label="Issue"><Select value={selState.outcome ?? ""} onChange={(e) => patchState(selState.key, { outcome: (e.target.value || null) as SMState["outcome"] })}>
              <option value="">Neutre</option><option value="approved">Approuvé</option><option value="rejected">Refusé (motif obligatoire)</option></Select></Field>}
            {!selState.final && <SwitchField checked={selState.on_hold} onChange={(v) => patchState(selState.key, { on_hold: v })} label="Mise en attente (motif obligatoire, relances)" />}
            {!selState.final && (
              <div className="space-y-2 rounded-lg border p-3">
                <SwitchField checked={!!selState.auto_assign} label="Affectation automatique (équilibrage de charge)"
                             onChange={(v) => patchState(selState.key, { auto_assign: v ? { pool: [], strategy: "least_loaded", exclusive: true, max_open: null } : null })} />
                {selState.auto_assign && <>
                  <Field label="Parmi" hint="Chaque document est affecté à une personne de ce groupe qui peut l'ouvrir."><AudiencePicker value={selState.auto_assign.pool}
                         onChange={(pool) => patchState(selState.key, { auto_assign: { ...selState.auto_assign!, pool } })} /></Field>
                  <Field label="Règle"><Select value={selState.auto_assign.strategy} onChange={(e) => patchState(selState.key, { auto_assign: { ...selState.auto_assign!, strategy: e.target.value as "least_loaded" } })}>
                    <option value="least_loaded">La personne la moins chargée</option><option value="round_robin">À tour de rôle</option></Select></Field>
                  <Field label="Documents en cours au plus par personne" hint="Au-delà, le document attend une personne disponible."><Input type="number" min={1} value={selState.auto_assign.max_open ?? ""}
                         onChange={(e) => patchState(selState.key, { auto_assign: { ...selState.auto_assign!, max_open: e.target.value ? Number(e.target.value) : null } })} placeholder="Sans limite" /></Field>
                  <SwitchField checked={selState.auto_assign.exclusive} onChange={(v) => patchState(selState.key, { auto_assign: { ...selState.auto_assign!, exclusive: v } })}
                               label="Réserver le traitement à la personne affectée" />
                </>}
              </div>
            )}
            <div className="text-xs">
              <div className="mb-1 font-medium">Étape de traduction (à l'arrivée dans cet état)</div>
              <div className="flex flex-wrap gap-1">
                {Object.entries(LANGS).map(([k, v]) => {
                  const on = (selState.translate_to ?? []).includes(k);
                  return <button key={k} type="button" onClick={() => patchState(selState.key, { translate_to: on ? (selState.translate_to ?? []).filter((x) => x !== k) : [...(selState.translate_to ?? []), k].slice(0, 5) })}
                                 className={on ? "rounded-full border border-primary bg-primary/10 px-2 py-0.5 text-primary" : "rounded-full border px-2 py-0.5 hover:bg-muted"}>{v}</button>;
                })}
              </div>
            </div>
            <Field label="Statut du document à l'entrée"><Select value={selState.document_status ?? ""} onChange={(e) => patchState(selState.key, { document_status: e.target.value || null })}>
              {Object.entries(DOC_STATUS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select></Field>
            <details className="rounded-md border p-2"><summary className="cursor-pointer text-xs font-medium"><Flag className="mr-1 inline size-3" />Modèle d'e-mail à cette étape</summary>
              <div className="mt-2 space-y-2">
                <Input placeholder="Objet — ex. [{workflow}] {title}" value={selState.mail_template?.subject ?? ""} onChange={(e) => patchState(selState.key, { mail_template: { subject: e.target.value, body: selState.mail_template?.body ?? "" } })} />
                <Textarea rows={4} placeholder="Corps — variables {title}, {step}, {sender}, {meta.xxx}…" value={selState.mail_template?.body ?? ""} onChange={(e) => patchState(selState.key, { mail_template: { subject: selState.mail_template?.subject ?? "", body: e.target.value } })} />
              </div></details>
          </>}
          {selTr && <>
            <div className="font-semibold">Transition : {state(selTr.from)?.name} → {state(selTr.to)?.name}</div>
            <Field label="Libellé du bouton"><Input value={selTr.name} onChange={(e) => patchTr(selTr.key, { name: e.target.value })} /></Field>
            <Field label="Qui a le droit" hint="Vide = toute personne pouvant voir le document."><AudiencePicker value={selTr.allowed} onChange={(v) => patchTr(selTr.key, { allowed: v })} /></Field>
            <Field label="Notifier"><AudiencePicker value={selTr.notify} onChange={(v) => patchTr(selTr.key, { notify: v })} /></Field>
            <SwitchField checked={selTr.require_comment} onChange={(v) => patchTr(selTr.key, { require_comment: v })} label="Commentaire obligatoire" />
            <div className="text-xs font-medium">Conditions sur les métadonnées</div>
            {selTr.conditions.map((c, i) => (
              <div key={i} className="flex gap-1">
                <Select className="h-8" value={c.field} onChange={(e) => patchTr(selTr.key, { conditions: selTr.conditions.map((x, j) => (j === i ? { ...x, field: e.target.value } : x)) })}>
                  <option value="">Champ…</option>{fields.map((f) => <option key={`${f.technical_name}-${f.id}`} value={f.technical_name}>{f.display_name}</option>)}</Select>
                <Select className="h-8 w-20" value={c.op} onChange={(e) => patchTr(selTr.key, { conditions: selTr.conditions.map((x, j) => (j === i ? { ...x, op: e.target.value } : x)) })}>
                  {Object.entries(OPS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select>
                <Input className="h-8" value={String(c.value ?? "")} onChange={(e) => patchTr(selTr.key, { conditions: selTr.conditions.map((x, j) => (j === i ? { ...x, value: e.target.value } : x)) })} />
                <Button size="icon" variant="ghost" className="size-8" onClick={() => patchTr(selTr.key, { conditions: selTr.conditions.filter((_, j) => j !== i) })}><Trash2 /></Button>
              </div>))}
            <Button size="sm" variant="ghost" onClick={() => patchTr(selTr.key, { conditions: [...selTr.conditions, { field: "", op: "eq", value: "" }] })}><Plus /> Condition</Button>
          </>}
        </div>
      </div>
    </Dialog>
  );
}
