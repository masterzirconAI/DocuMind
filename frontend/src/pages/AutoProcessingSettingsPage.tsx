/** Administration → Traitement automatique: the tenant option that holds incoming documents until a member processes them. */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Clock, Inbox, Languages, Mail, ScanLine, Sparkles, Upload, UserCheck, Wand2 } from "lucide-react";
import { useDocumentTypes } from "@/hooks/queries";
import { toast } from "sonner";
import { api } from "@/api/client";
import { t } from "@/i18n";
import { cn } from "@/utils/format";
import { Badge, Button, Card, CardHeader, ChoiceCard, Input, PageHeader, Switch } from "@/components/ui/primitives";

export interface AutoConfig {
  enabled: boolean; hold_incoming: boolean; ocr_at_intake: boolean; sources: string[];
  delay_hours: number | null; allow_user_toggle: boolean; default_user_on: boolean; pending?: number;
}

const SOURCES = [
  { code: "upload", label: "Dépôts manuels", hint: "Fichiers déposés dans l'application", icon: Upload },
  { code: "email", label: "E-mails", hint: "Boîtes de réception reliées", icon: Mail },
  { code: "connector", label: "Scanners et connecteurs", hint: "Dossiers surveillés, SFTP, SharePoint, S3, Drive…", icon: ScanLine },
];

function Row({ title, hint, children, disabled }: { title: string; hint: string; children: React.ReactNode; disabled?: boolean }) {
  return (
    <div className={cn("flex items-start justify-between gap-6 px-5 py-4", disabled && "opacity-50")}>
      <div className="min-w-0"><div className="text-sm font-medium">{title}</div><p className="mt-0.5 text-xs text-muted-foreground">{hint}</p></div>
      <div className="shrink-0">{children}</div>
    </div>
  );
}

export default function AutoProcessingSettingsPage() {
  const qc = useQueryClient();
  const cfg = useQuery({ queryKey: ["auto-processing", "config"], queryFn: () => api<AutoConfig>("/auto-processing/config") });
  const [f, setF] = useState<AutoConfig | null>(null);
  const [saving, setSaving] = useState(false);
  useEffect(() => { if (cfg.data && !f) setF(cfg.data); }, [cfg.data, f]);
  if (!f) return <PageHeader title={t("Traitement automatique")} />;

  const off = !f.enabled;
  const toggleSource = (code: string) =>
    setF({ ...f, sources: f.sources.includes(code) ? f.sources.filter((s) => s !== code) : [...f.sources, code] });

  const save = async () => {
    setSaving(true);
    try {
      const { pending: _p, ...body } = f;
      const out = await api<AutoConfig>("/auto-processing/config", { method: "PUT", body });
      setF({ ...out, pending: f.pending });
      qc.invalidateQueries({ queryKey: ["auto-processing"] });
      qc.invalidateQueries({ queryKey: ["workspace"] });
      toast.success(t("Réglages enregistrés"));
    } catch (e) {
      toast.error((e as Error).message);
    } finally { setSaving(false); }
  };

  return (
    <div className="space-y-6 pb-24">
      <PageHeader title={t("Traitement automatique")}
                  description={t("Les documents reçus attendent qu'un membre les traite. Il peut les traiter lui-même ou demander un traitement automatique : classement dans le bon type, OCR et extraction des métadonnées.")} />

      <Card className={cn("overflow-hidden", f.enabled && "border-primary/40")}>
        <div className="flex items-center gap-4 p-5">
          <div className={cn("flex size-11 items-center justify-center rounded-xl", f.enabled ? "gradient-brand text-white" : "bg-muted text-muted-foreground")}>
            <Wand2 className="size-5" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2 font-semibold">
              {t("Activer le traitement automatique")}
              {f.enabled ? <Badge tone="green">{t("Activé")}</Badge> : <Badge tone="neutral">{t("Désactivé")}</Badge>}
            </div>
            <p className="text-sm text-muted-foreground">
              {f.enabled ? t("Les documents reçus attendent dans la corbeille « En attente de traitement » du poste de traitement.")
                : t("Désactivé, chaque document est classé et analysé dès son arrivée, comme aujourd'hui.")}
            </p>
          </div>
          <Switch checked={f.enabled} onChange={(v) => setF({ ...f, enabled: v })} label={t("Activer le traitement automatique")} />
        </div>
        {f.enabled && (f.pending ?? 0) > 0 && (
          <Link to="/workspace" className="flex items-center gap-2 border-t border-border/70 bg-primary/5 px-5 py-2.5 text-sm text-primary hover:bg-primary/10">
            <Inbox className="size-4" /> {f.pending} {t("document(s) en attente de traitement")} — {t("ouvrir le poste de traitement")}
          </Link>
        )}
      </Card>

      <Card className={cn(off && "pointer-events-none opacity-60")}>
        <CardHeader icon={Inbox} title={t("Réception des documents")} description={t("Quels documents attendent un membre avant d'être traités.")} />
        <div className="grid gap-3 px-5 pb-4 sm:grid-cols-3">
          {SOURCES.map((s) => (
            <ChoiceCard key={s.code} checked={f.sources.includes(s.code)} onChange={() => toggleSource(s.code)} icon={s.icon}
                        title={t(s.label)} description={t(s.hint)} />
          ))}
        </div>
        <div className="divide-y divide-border/60 border-t border-border/60">
          <Row title={t("Mettre les documents en attente")} hint={t("Désactivé, tous les documents sont traités automatiquement dès leur arrivée.")}>
            <Switch checked={f.hold_incoming} onChange={(v) => setF({ ...f, hold_incoming: v })} label={t("Mettre les documents en attente")} />
          </Row>
          <Row title={t("OCR dès la réception")} hint={t("Les documents en attente sont déjà consultables par leur texte. Désactivé, l'OCR n'a lieu qu'au moment du traitement.")}>
            <Switch checked={f.ocr_at_intake} onChange={(v) => setF({ ...f, ocr_at_intake: v })} label={t("OCR dès la réception")} />
          </Row>
          <Row title={t("Traiter automatiquement après un délai")} hint={t("Un document encore en attente après ce délai est traité automatiquement. Laissez vide pour ne jamais le faire.")}>
            <div className="w-36">
              <Input type="number" min={1} max={720} icon={Clock} suffix="h" value={f.delay_hours ?? ""} placeholder={t("Jamais")}
                     onChange={(e) => setF({ ...f, delay_hours: e.target.value ? Number(e.target.value) : null })} aria-label={t("Délai en heures")} />
            </div>
          </Row>
        </div>
      </Card>

      <Card className={cn(off && "pointer-events-none opacity-60")}>
        <CardHeader icon={UserCheck} title={t("Autotraitement des membres")} description={t("Chaque membre peut faire traiter automatiquement ses propres documents dès leur arrivée.")} />
        <div className="divide-y divide-border/60 border-t border-border/60">
          <Row title={t("Autoriser l'autotraitement personnel")} hint={t("Le membre l'active depuis le poste de traitement, corbeille « En attente de traitement ».")}>
            <Switch checked={f.allow_user_toggle} onChange={(v) => setF({ ...f, allow_user_toggle: v })} label={t("Autoriser l'autotraitement personnel")} />
          </Row>
          <Row title={t("Autotraitement activé par défaut")} hint={t("Pour les membres qui n'ont pas encore fait de choix.")}>
            <Switch checked={f.default_user_on} onChange={(v) => setF({ ...f, default_user_on: v })} label={t("Autotraitement activé par défaut")} />
          </Row>
        </div>
      </Card>

      <TranslationSettings />

      <Card className="border-dashed">
        <div className="flex gap-3 p-5 text-sm text-muted-foreground">
          <Sparkles className="mt-0.5 size-4 shrink-0 text-primary" />
          <p>
            {t("Le classement et l'extraction utilisent le fournisseur d'IA de l'organisation (Administration → Intelligence IA) et les règles des types documentaires. Sans fournisseur d'IA, les règles d'extraction s'appliquent et un document qui n'a pas pu être classé arrive dans le centre de validation.")}
          </p>
        </div>
      </Card>

      <div className="fixed inset-x-0 bottom-0 z-30 border-t border-border/70 bg-card/90 backdrop-blur md:left-64">
        <div className="mx-auto flex max-w-[1400px] items-center justify-end gap-2 py-3 pl-4 pr-4 sm:pr-48 md:pl-8">
          <Button variant="ghost" onClick={() => setF(cfg.data ?? f)}>{t("Annuler")}</Button>
          <Button onClick={save} loading={saving} disabled={f.enabled && f.sources.length === 0} data-testid="auto-save">{t("Enregistrer")}</Button>
        </div>
      </div>
    </div>
  );
}


interface TrCfg { enabled: boolean; languages: string[]; document_type_ids: string[]; skip_same_language: boolean; languages_available: Record<string, string> }

function TranslationSettings() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["translation-config"], queryFn: () => api<TrCfg>("/translation/config") });
  const types = useDocumentTypes();
  const c = q.data;
  if (!c) return null;
  const put = async (patch: Partial<TrCfg>) => {
    try { qc.setQueryData(["translation-config"], await api<TrCfg>("/translation/config", { method: "PUT", body: patch })); toast.success(t("Réglages enregistrés")); }
    catch (e) { toast.error((e as Error).message); }
  };
  const toggle = (list: string[], v: string) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  return (
    <Card data-testid="translation-settings">
      <CardHeader icon={Languages} title={t("Traduction automatique")} description={t("Chaque document reçu est traduit dans les langues choisies ; l'original est conservé et la traduction s'affiche à côté (onglet Traductions). Possible aussi à la demande et comme étape de workflow.")}
                  actions={<Switch checked={c.enabled} onChange={(v) => put({ enabled: v })} label={t("Traduction automatique")} />} />
      <div className={cn("space-y-3 border-t border-border/60 px-5 py-4", !c.enabled && "opacity-60")}>
        <div className="flex flex-wrap gap-1.5">
          {Object.entries(c.languages_available).map(([k, v]) => (
            <button key={k} type="button" onClick={() => put({ languages: toggle(c.languages, k).slice(0, 5) })}
                    className={cn("rounded-full border px-2.5 py-0.5 text-xs capitalize", c.languages.includes(k) ? "border-primary bg-primary/10 text-primary" : "hover:bg-muted")}>{v}</button>))}
        </div>
        <div className="flex flex-wrap gap-1.5 text-xs">
          <span className="text-muted-foreground">{t("Types concernés (aucun = tous) :")}</span>
          {(types.data ?? []).map((ty) => (
            <button key={ty.id} type="button" onClick={() => put({ document_type_ids: toggle(c.document_type_ids, ty.id) })}
                    className={cn("rounded-full border px-2 py-0.5", c.document_type_ids.includes(ty.id) ? "border-primary bg-primary/10 text-primary" : "hover:bg-muted")}>{ty.name}</button>))}
        </div>
      </div>
    </Card>
  );
}
