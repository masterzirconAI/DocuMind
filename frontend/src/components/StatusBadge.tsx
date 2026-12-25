import { CheckCircle2, CircleDashed, CircleSlash, Loader2, XCircle, MinusCircle } from "lucide-react";
import { Badge } from "@/components/ui/primitives";
import type { DocumentStatus, StepStatus } from "@/types/api";
import { t } from "@/i18n";

const DOC: Record<DocumentStatus, { label: string; tone: "neutral" | "blue" | "green" | "amber" | "red" }> = {
  uploaded: { label: t("Déposé"), tone: "neutral" },
  processing: { label: t("En traitement"), tone: "blue" },
  pending_validation: { label: t("À valider"), tone: "amber" },
  published: { label: t("Publié"), tone: "green" },
  rejected: { label: t("Rejeté"), tone: "red" },
  archived: { label: t("Archivé"), tone: "neutral" },
  failed: { label: t("Échec"), tone: "red" },
};

export function DocumentStatusBadge({ status }: { status: DocumentStatus }) {
  const s = DOC[status];
  return (
    <Badge tone={s.tone}>
      {status === "processing" && <Loader2 className="size-3 animate-spin" />}
      {s.label}
    </Badge>
  );
}

const STEP: Record<StepStatus, { label: string; tone: "neutral" | "blue" | "green" | "amber" | "red"; icon: typeof CheckCircle2 }> = {
  pending: { label: t("En attente"), tone: "neutral", icon: CircleDashed },
  running: { label: t("En cours"), tone: "blue", icon: Loader2 },
  completed: { label: t("Terminé"), tone: "green", icon: CheckCircle2 },
  failed: { label: t("Échec"), tone: "red", icon: XCircle },
  skipped: { label: t("Ignoré"), tone: "neutral", icon: MinusCircle },
  not_configured: { label: t("Non configuré"), tone: "amber", icon: CircleSlash },
};

export function StepBadge({ status }: { status: StepStatus }) {
  const s = STEP[status];
  const Icon = s.icon;
  return (
    <Badge tone={s.tone}>
      <Icon className={`size-3 ${status === "running" ? "animate-spin" : ""}`} />
      {s.label}
    </Badge>
  );
}

export const STEP_LABELS: Record<string, string> = {
  antivirus: t("Contrôle antivirus"),
  text_extraction: t("OCR & extraction du texte"),
  language: t("Détection de la langue"),
  intake: t("Réception (attente de traitement)"),
  splitting: t("Découpage"),
  classification: t("Classification IA"),
  metadata_extraction: t("Extraction des métadonnées"),
  indexing: t("Indexation"),
  publication: t("Publication"),
};
