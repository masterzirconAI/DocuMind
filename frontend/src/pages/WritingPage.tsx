import { useSearchParams } from "react-router-dom";
import { Card, PageHeader } from "@/components/ui/primitives";
import { WritingAssistant } from "@/features/writing/WritingAssistant";

export default function WritingPage() {
  const [params] = useSearchParams();
  return (
    <div className="space-y-5">
      <PageHeader title="Rédiger avec Victor" description="Décrivez le document voulu : Victor le rédige avec le modèle de son type et propose ses métadonnées. Vous relisez, ajustez, puis validez : le document est créé, classé et indexé."
                  victor={false} />
      <Card className="p-5"><WritingAssistant initialTypeId={params.get("type") ?? undefined} sourceDocumentId={params.get("source") ?? undefined} /></Card>
    </div>);
}
