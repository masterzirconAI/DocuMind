import { useEffect, useState } from "react";
import { Archive, ArrowDown, ArrowUp, Calendar, CheckSquare, Hash, Link2, List, Plus, Search, Settings2, Shapes, Tag, Trash2, Type, WandSparkles, ListChecks, Euro, AlignLeft, Clock, FolderTree } from "lucide-react";
import { toast } from "sonner";
import { api, ApiError } from "@/api/client";
import { useDocumentTypes, useObjectTypes } from "@/hooks/queries";
import { useQueryClient } from "@tanstack/react-query";
import { useCan } from "@/stores/session";
import type { DataType, DocumentType, MetadataField } from "@/types/api";
import { cn } from "@/utils/format";
import { Badge, Button, Card, CardHeader, EmptyState, Field, Input, PageHeader, Select, Switch, Textarea } from "@/components/ui/primitives";

const DATA_TYPES: { value: DataType; label: string }[] = [
  { value: "text", label: "Texte" },
  { value: "long_text", label: "Texte long" },
  { value: "integer", label: "Entier" },
  { value: "decimal", label: "Décimal" },
  { value: "currency", label: "Montant" },
  { value: "date", label: "Date" },
  { value: "datetime", label: "Date et heure" },
  { value: "boolean", label: "Oui / Non" },
  { value: "dropdown", label: "Liste" },
  { value: "multi_select", label: "Choix multiple" },
  { value: "reference", label: "Référence" },
];

const TYPE_ICON: Record<DataType, typeof Type> = { text: Type, long_text: AlignLeft, integer: Hash, decimal: Hash, currency: Euro, date: Calendar, datetime: Clock,
  boolean: CheckSquare, dropdown: List, multi_select: ListChecks, reference: Link2, calculated: Hash };

type Draft = Omit<DocumentType, "id" | "schema_version" | "document_count"> & { id?: string };

type Kind = "document" | "object";
const KIND = {
  document: {
    api: "/document-types", key: "document-types", perm: "document_type", title: "Types documentaires",
    description: "Définissez vos types de documents et leurs métadonnées — sans développement. Chaque modification structurelle crée une nouvelle version du schéma.",
    unit: "docs", fieldsTitle: "Métadonnées",
  },
  object: {
    api: "/object-types", key: "object-types", perm: "object_type", title: "Types d'objets métier",
    description: "Éléments non documentaires (fournisseurs, clients, projets, équipements…) : leurs attributs alimentent les métadonnées des documents et servent de propriétés de référence.",
    unit: "objets", fieldsTitle: "Attributs",
  },
} as const;

const emptyField = (kind: Kind): MetadataField => ({
  technical_name: "", display_name: "", data_type: "text", required: false, validation_rules: {}, allowed_values: null,
  searchable: true, visible: true, ai_extraction_enabled: kind === "document", sensitive: false, requires_human_validation: false,
  description: null, extraction_prompt: null,
});

const slugify = (s: string) =>
  s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").replace(/^(\d)/, "f_$1").slice(0, 60);

export function TypeDesigner({ kind }: { kind: Kind }) {
  const cfg = KIND[kind];
  const docTypes = useDocumentTypes();
  const objectTypes = useObjectTypes();
  const { data: rawTypes = [], isLoading } = kind === "document" ? docTypes : objectTypes;
  const types = rawTypes as (DocumentType & { object_count?: number })[];
  const qc = useQueryClient();
  const can = useCan();
  const [selected, setSelected] = useState<string | "new" | null>(null);
  const [typeFilter, setTypeFilter] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [saving, setSaving] = useState(false);
  const editable = can(`${cfg.perm}:update`) || (selected === "new" && can(`${cfg.perm}:create`));

  useEffect(() => {
    if (selected === null && types.length) setSelected(types[0].id);
  }, [types, selected]);

  useEffect(() => {
    if (selected === "new")
      setDraft({ code: "", name: "", description: "", color: "#2563eb", icon: null, requires_validation: false, classification_hints: "", is_active: true, fields: [] });
    else {
      const t = types.find((x) => x.id === selected);
      if (t) setDraft(structuredClone(t));
    }
  }, [selected, types]);

  const setField = (i: number, patch: Partial<MetadataField>) =>
    setDraft((d) => d && { ...d, fields: d.fields.map((f, j) => (j === i ? { ...f, ...patch } : f)) });
  const move = (i: number, dir: -1 | 1) =>
    setDraft((d) => {
      if (!d) return d;
      const fields = [...d.fields];
      const [x] = fields.splice(i, 1);
      fields.splice(i + dir, 0, x);
      return { ...d, fields };
    });

  const save = async () => {
    if (!draft) return;
    setSaving(true);
    const body = {
      ...draft,
      code: draft.code || slugify(draft.name),
      fields: draft.fields.map(({ position: _p, ...f }) => ({
        ...f,
        technical_name: f.technical_name || slugify(f.display_name),
        allowed_values: f.data_type === "dropdown" || f.data_type === "multi_select" ? f.allowed_values ?? [] : null,
      })),
    };
    try {
      const saved = await api<DocumentType>(selected === "new" ? cfg.api : `${cfg.api}/${selected}`, {
        method: selected === "new" ? "POST" : "PUT",
        body,
      });
      await qc.invalidateQueries({ queryKey: [cfg.key] });
      setSelected(saved.id);
      toast.success(`Type enregistré — schéma v${saved.schema_version}`);
    } catch (e) {
      const details = e instanceof ApiError && Array.isArray(e.details) ? ` (${(e.details as { loc: string[] }[]).map((d) => d.loc.slice(-2).join(".")).join(", ")})` : "";
      toast.error((e as Error).message + details);
    } finally {
      setSaving(false);
    }
  };

  const remove = async () => {
    if (!selected || selected === "new") return;
    try {
      const r = await api<{ message: string }>(`${cfg.api}/${selected}`, { method: "DELETE" });
      toast.success(r.message);
      setSelected(null);
      qc.invalidateQueries({ queryKey: [cfg.key] });
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  return (
    <>
      <PageHeader title={cfg.title} description={cfg.description}
        actions={can(`${cfg.perm}:create`) && <Button onClick={() => setSelected("new")}><Plus /> Nouveau type</Button>} />
      <div className="grid gap-6 lg:grid-cols-[280px_1fr]">
        <Card className="h-fit p-2">
          {types.length > 6 && <div className="p-1 pb-2"><Input icon={Search} placeholder="Rechercher un type" value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)} /></div>}
          {isLoading ? null : types.length === 0 && selected !== "new" ? (
            <EmptyState icon={Shapes} title="Aucun type" />
          ) : (
            <ul>
              {types.filter((t) => !typeFilter || t.name.toLowerCase().includes(typeFilter.toLowerCase())).map((t) => (
                <li key={t.id}>
                  <button onClick={() => setSelected(t.id)}
                          className={cn("flex w-full items-center gap-3 rounded-xl px-2.5 py-2 text-left text-sm transition", selected === t.id ? "bg-primary/10 ring-1 ring-primary/20" : "hover:bg-muted")}>
                    <span className="flex size-8 shrink-0 items-center justify-center rounded-lg text-white shadow-sm" style={{ background: t.color ?? "#94a3b8" }}><Shapes className="size-4" /></span>
                    <span className="min-w-0 flex-1">
                      <span className={cn("block truncate font-medium", !t.is_active && "text-muted-foreground line-through")}>{t.name}</span>
                      <span className="text-xs text-muted-foreground">{t.fields.length} champs · {kind === "document" ? t.document_count : t.object_count ?? 0} {cfg.unit} · v{t.schema_version}</span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>

        {draft && (
          <div className="space-y-6">
            <Card>
              <CardHeader icon={Settings2} title="Général" description={selected === "new" ? "Nouveau type" : `Schéma version ${types.find((t) => t.id === selected)?.schema_version ?? 1}`} />
              <div className="px-5 pb-5">
              <div className="grid gap-4 md:grid-cols-[1fr_1fr_120px]">
                <Field label="Nom" required><Input value={draft.name} disabled={!editable} onChange={(e) => setDraft({ ...draft, name: e.target.value })} /></Field>
                <Field label="Code technique" hint="Généré depuis le nom si vide">
                  <Input value={draft.code} disabled={!editable} placeholder={slugify(draft.name)} onChange={(e) => setDraft({ ...draft, code: e.target.value })} className="font-mono text-xs" />
                </Field>
                <Field label="Couleur"><Input type="color" value={draft.color ?? "#2563eb"} disabled={!editable} onChange={(e) => setDraft({ ...draft, color: e.target.value })} className="h-10 cursor-pointer p-1" /></Field>
              </div>
              <div className="mt-4 grid gap-4 md:grid-cols-2">
                <Field label="Description" optional><Textarea rows={2} value={draft.description ?? ""} disabled={!editable} onChange={(e) => setDraft({ ...draft, description: e.target.value })} /></Field>
                {kind === "document" && (
                  <Field label="Indices de classification IA" optional hint="Mots et formulations typiques, utilisés par la classification automatique.">
                    <Textarea rows={2} value={draft.classification_hints ?? ""} disabled={!editable} onChange={(e) => setDraft({ ...draft, classification_hints: e.target.value })} />
                  </Field>
                )}
              </div>
              <div className="mt-4 grid gap-3 text-sm sm:grid-cols-3">
                {kind === "document" && <label className="flex items-center justify-between gap-2 rounded-xl border border-border/80 px-3 py-2.5"><span>Validation humaine requise</span><Switch checked={draft.requires_validation} disabled={!editable} onChange={(v) => setDraft({ ...draft, requires_validation: v })} /></label>}
                {kind === "document" && <label className="flex items-center justify-between gap-2 rounded-xl border border-border/80 px-3 py-2.5" title="Si la plateforme océrise automatiquement tous les documents, ce réglage ne s'applique pas."><span>OCR sur ce type<span className="block text-[11px] text-muted-foreground">quand l'OCR automatique n'est pas imposé</span></span><Switch checked={draft.ocr_enabled ?? true} disabled={!editable} onChange={(v) => setDraft({ ...draft, ocr_enabled: v })} /></label>}
                <label className="flex items-center justify-between gap-2 rounded-xl border border-border/80 px-3 py-2.5"><span>Type actif</span><Switch checked={draft.is_active} disabled={!editable} onChange={(v) => setDraft({ ...draft, is_active: v })} /></label>
              </div>
              </div>
            </Card>
            {kind === "document" && (
              <Card className="px-5 pb-5">
                <div className="-mx-5 mb-4"><CardHeader icon={Archive} title="Conservation" /></div>
                <p className="mb-4 -mt-2 text-xs text-muted-foreground">Durée légale de conservation des documents de ce type. À l'échéance, rien n'est détruit sans décision d'un administrateur (Administration › Conservation). Un document sous blocage juridique est figé.</p>
                <div className="grid gap-4 md:grid-cols-4">
                  <Field label="Durée (années)"><Input type="number" min={0} max={200} disabled={!editable} value={draft.retention_rule?.years ?? ""}
                    onChange={(e) => { const y = e.target.value === "" ? null : Number(e.target.value); setDraft({ ...draft, retention_rule: y == null && !draft.retention_rule?.months ? null : { from: "created", action: "review", ...draft.retention_rule, years: y ?? 0 } }); }} /></Field>
                  <Field label="+ mois"><Input type="number" min={0} max={11} disabled={!editable || !draft.retention_rule} value={draft.retention_rule?.months ?? 0}
                    onChange={(e) => draft.retention_rule && setDraft({ ...draft, retention_rule: { ...draft.retention_rule, months: Number(e.target.value) } })} /></Field>
                  <Field label="À compter de">
                    <Select disabled={!editable || !draft.retention_rule} value={draft.retention_rule?.from ?? "created"}
                            onChange={(e) => draft.retention_rule && setDraft({ ...draft, retention_rule: { ...draft.retention_rule, from: e.target.value } })}>
                      <option value="created">Date d'entrée dans la GED</option>
                      {draft.fields.filter((f) => f.data_type === "date").map((f) => <option key={f.technical_name} value={`metadata:${f.technical_name || slugify(f.display_name)}`}>{f.display_name}</option>)}
                    </Select>
                  </Field>
                  <Field label="À l'échéance">
                    <Select disabled={!editable || !draft.retention_rule} value={draft.retention_rule?.action ?? "review"}
                            onChange={(e) => draft.retention_rule && setDraft({ ...draft, retention_rule: { ...draft.retention_rule, action: e.target.value as "review" | "archive" | "destroy" } })}>
                      <option value="review">Revue par un administrateur</option><option value="archive">Archivage automatique</option><option value="destroy">Proposer la destruction</option>
                    </Select>
                  </Field>
                </div>
                {draft.retention_rule && <button className="mt-2 text-xs text-primary hover:underline" disabled={!editable} onClick={() => setDraft({ ...draft, retention_rule: null })}>Supprimer la règle de conservation</button>}
              </Card>
            )}
            {kind === "document" && (
              <Card className="px-5 pb-5">
                <div className="-mx-5 mb-4"><CardHeader icon={FolderTree} title="Nommage et classeur" /></div>
                <p className="mb-4 -mt-2 text-xs text-muted-foreground">
                  Variables : {"{nom_technique}"} d'une métadonnée, {"{type}"}, {"{year}"}, {"{month}"}, {"{date}"}. Le titre n'est plus recalculé dès qu'un utilisateur le renomme.
                </p>
                <div className="grid gap-4 md:grid-cols-3">
                  <Field label="Modèle de titre" hint="Ex. : {type} {fournisseur} n°{numero_facture}">
                    <Input value={draft.title_template ?? ""} disabled={!editable} onChange={(e) => setDraft({ ...draft, title_template: e.target.value || null })} className="font-mono text-xs" />
                  </Field>
                  <Field label="Classeur : mot-clé primaire" hint="Métadonnée qui regroupe les documents dans un classeur">
                    <Select value={draft.binder_rule?.key_field ?? ""} disabled={!editable}
                            onChange={(e) => setDraft({ ...draft, binder_rule: e.target.value ? { ...draft.binder_rule, key_field: e.target.value } : null })}>
                      <option value="">Pas de classeur</option>
                      {draft.fields.filter((f) => f.technical_name || f.display_name).map((f) => (
                        <option key={f.technical_name || f.display_name} value={f.technical_name || slugify(f.display_name)}>{f.display_name}</option>))}
                    </Select>
                  </Field>
                  <Field label="Nom du classeur" hint="Ex. : {fournisseur} — {year}">
                    <Input value={draft.binder_rule?.name_template ?? ""} disabled={!editable || !draft.binder_rule?.key_field} className="font-mono text-xs"
                           onChange={(e) => setDraft({ ...draft, binder_rule: { ...draft.binder_rule, name_template: e.target.value || undefined } })} />
                  </Field>
                </div>
              </Card>
            )}

            <Card>
              <CardHeader icon={Tag} title={`${cfg.fieldsTitle} (${draft.fields.length})`} description="Les champs que l'on renseigne (ou que l'IA extrait) pour chaque document de ce type."
                          actions={editable && <Button size="sm" variant="outline" onClick={() => setDraft({ ...draft, fields: [...draft.fields, emptyField(kind)] })}><Plus /> Ajouter un champ</Button>} />
              <ul className="space-y-3 px-5 pb-5">
                {draft.fields.map((f, i) => {
                  const TIcon = TYPE_ICON[f.data_type] ?? Type;
                  return (
                  <li key={f.id ?? `new-${i}`} className="space-y-3 rounded-xl border border-border/80 bg-card p-4 transition hover:border-primary/30">
                    <div className="grid items-end gap-3 md:grid-cols-[auto_1fr_1fr_170px_auto]">
                      <span className="mb-1 flex size-9 items-center justify-center rounded-lg bg-primary/10 text-primary" title={DATA_TYPES.find((d) => d.value === f.data_type)?.label}><TIcon className="size-4" /></span>
                      <Field label="Libellé" required><Input placeholder="Ex. : Numéro de facture" value={f.display_name} disabled={!editable} onChange={(e) => setField(i, { display_name: e.target.value })} /></Field>
                      <Field label="Nom technique"><Input placeholder={slugify(f.display_name) || "nom_technique"} value={f.technical_name} disabled={!editable} className="font-mono text-xs"
                             onChange={(e) => setField(i, { technical_name: e.target.value })} /></Field>
                      <Field label="Type de donnée"><Select value={f.data_type} disabled={!editable} onChange={(e) => setField(i, { data_type: e.target.value as DataType })}>
                        {DATA_TYPES.map((d) => <option key={d.value} value={d.value}>{d.label}</option>)}
                      </Select></Field>
                      {editable && (
                        <div className="flex gap-1">
                          <Button variant="ghost" size="icon" aria-label="Monter" disabled={i === 0} onClick={() => move(i, -1)}><ArrowUp /></Button>
                          <Button variant="ghost" size="icon" aria-label="Descendre" disabled={i === draft.fields.length - 1} onClick={() => move(i, 1)}><ArrowDown /></Button>
                          <Button variant="ghost" size="icon" aria-label="Supprimer le champ" onClick={() => setDraft({ ...draft, fields: draft.fields.filter((_, j) => j !== i) })}><Trash2 className="text-destructive" /></Button>
                        </div>
                      )}
                    </div>
                    {(f.data_type === "dropdown" || f.data_type === "multi_select") && (
                      <Input placeholder="Valeurs autorisées, séparées par des virgules" disabled={!editable}
                             value={(f.allowed_values ?? []).join(", ")}
                             onChange={(e) => setField(i, { allowed_values: e.target.value.split(",").map((v) => v.trim()).filter(Boolean) })} />
                    )}
                    {f.data_type === "reference" && (
                      <div className="flex flex-wrap items-center gap-3 rounded-md bg-muted/40 p-2 text-xs">
                        <span className="font-medium">Référence vers</span>
                        <Select className="h-8 w-auto min-w-[220px]" disabled={!editable}
                                value={f.validation_rules?.document_type_code ? `doc:${f.validation_rules.document_type_code}` : f.validation_rules?.object_type_code ? `obj:${f.validation_rules.object_type_code}` : ""}
                                onChange={(e) => {
                                  const [k, code] = e.target.value.split(":");
                                  const { object_type_code: _o, document_type_code: _d, ...rest } = f.validation_rules ?? {};
                                  setField(i, { validation_rules: { ...rest, ...(k === "obj" ? { object_type_code: code } : k === "doc" ? { document_type_code: code } : {}) } });
                                }}>
                          <option value="">Texte libre</option>
                          <optgroup label="Classes de référence">{(objectTypes.data ?? []).map((o) => <option key={o.code} value={`obj:${o.code}`}>{o.name}</option>)}</optgroup>
                          {kind === "document" && <optgroup label="Documents d'un autre type">{(docTypes.data ?? []).filter((t) => t.code !== draft.code).map((t) => <option key={t.code} value={`doc:${t.code}`}>{t.name}</option>)}</optgroup>}
                        </Select>
                        {kind === "document" && !!f.validation_rules?.object_type_code && (
                          <label className="flex items-center gap-1.5">
                            <Switch checked={!!f.validation_rules?.autofill} disabled={!editable}
                                    onChange={(v) => setField(i, { validation_rules: { ...f.validation_rules, autofill: v } })} />
                            Alimenter les autres champs depuis l'objet choisi
                          </label>
                        )}
                      </div>
                    )}
                    <div className="flex flex-wrap items-center gap-1.5 text-xs">
                      {(([
                        ["required", "Obligatoire"], ["searchable", "Recherchable"], ["visible", "Visible"],
                        ["ai_extraction_enabled", "Extraction IA"], ["sensitive", "Sensible"], ["requires_human_validation", "Validation humaine"],
                      ] as const).filter(([k]) => kind === "document" || (k !== "ai_extraction_enabled" && k !== "requires_human_validation"))).map(([k, label]) => (
                        <button key={k} type="button" aria-pressed={!!f[k]} disabled={!editable} onClick={() => setField(i, { [k]: !f[k] } as Partial<MetadataField>)}
                                className={cn("inline-flex items-center gap-1 rounded-full border px-2.5 py-1 font-medium transition disabled:cursor-not-allowed",
                                              f[k] ? "border-primary/40 bg-primary/10 text-primary" : "border-border text-muted-foreground hover:border-primary/30")}>
                          {k === "ai_extraction_enabled" && <WandSparkles className="size-3" />}{label}
                        </button>
                      ))}
                      {f.sensitive && <Badge tone="amber">Masqué par défaut</Badge>}
                    </div>
                    {kind === "document" && f.ai_extraction_enabled && (
                      <Textarea rows={2} placeholder="Consigne d'extraction IA (optionnelle) — ex. « numéro commençant par FA- en haut à droite »" disabled={!editable}
                                value={f.extraction_prompt ?? ""} onChange={(e) => setField(i, { extraction_prompt: e.target.value })} className="text-xs" />
                    )}
                  </li>); })}
                {draft.fields.length === 0 && <li className="rounded-xl border border-dashed border-border px-5 py-8 text-center text-sm text-muted-foreground">Aucun champ défini. Ajoutez les informations à retrouver sur ces documents (numéro, date, montant…).</li>}
              </ul>
            </Card>

            {editable && (
              <div className="sticky bottom-3 z-10 -mx-1 flex justify-between rounded-xl border border-border/70 bg-card/90 py-3 pl-4 pr-4 shadow-lift backdrop-blur sm:mr-36">
                {selected !== "new" && can(`${cfg.perm}:delete`) ? (
                  <Button variant="ghost" className="text-destructive" onClick={remove}><Trash2 /> Supprimer</Button>
                ) : <span />}
                <Button onClick={save} loading={saving} disabled={!draft.name}>Enregistrer le type</Button>
              </div>
            )}
          </div>
        )}
      </div>
    </>
  );
}
