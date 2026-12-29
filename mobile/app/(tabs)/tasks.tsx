import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "expo-router";
import { useState } from "react";
import { RefreshControl, ScrollView, View } from "react-native";
import { api } from "@/api";
import { date } from "@/format";
import { t } from "@/i18n";
import { useCan, useSession } from "@/session";
import type { Assignment, WorkflowTask } from "@/types";
import { Button, Card, Empty, Field, Line, Loading, Notice, Row, Text } from "@/ui";

interface Item {
  key: string; title: string; detail: string; note?: string | null; documentId?: string;
  path: string; actions: { label: string; decision: string; primary?: boolean; comment?: boolean }[];
}

const fromTask = (w: WorkflowTask): Item => ({
  key: `w${w.id}`, title: w.document?.title ?? w.workflow, documentId: w.document?.id,
  detail: [w.workflow, w.step_name, w.due_at && `${w.overdue ? t("En retard, attendu le") : t("Pour le")} ${date(w.due_at)}`].filter(Boolean).join(" · "),
  path: `/workflows/tasks/${w.id}/decision`,
  actions: [{ label: t("Approuver"), decision: "approve", primary: true }, { label: t("Rejeter"), decision: "reject", comment: true }],
});
const ACTIONS: Record<Assignment["purpose"], () => Item["actions"]> = {
  validation: () => [{ label: t("Approuver"), decision: "approved", primary: true }, { label: t("Rejeter"), decision: "rejected", comment: true }],
  review: () => [{ label: t("Envoyer mon avis"), decision: "commented", primary: true, comment: true }],
  information: () => [{ label: t("J'ai pris connaissance"), decision: "acknowledged", primary: true }],
};
const fromAssignment = (a: Assignment): Item => ({
  key: `a${a.id}`, title: a.target_label, documentId: a.document_ids.length === 1 ? a.document_ids[0] : undefined, note: a.instructions,
  detail: [a.purpose_label, a.created_by && t("demandé par {name}", { name: a.created_by }), a.due_at && `${t("Pour le")} ${date(a.due_at)}`].filter(Boolean).join(" · "),
  path: `/assignments/${a.id}/decision`, actions: ACTIONS[a.purpose](),
});

export default function Tasks() {
  const can = useCan();
  const serviceId = useSession((s) => s.serviceId);
  const { data, error, isLoading, isRefetching, refetch } = useQuery({
    queryKey: ["tasks", serviceId],
    queryFn: async () => {
      const [tasks, assignments] = await Promise.all([
        can("workflow:read") ? api<WorkflowTask[]>("/workflows/tasks") : [],
        can("document:read") ? api<Assignment[]>("/assignments", { query: { box: "inbox" } }) : [],
      ]);
      return [...tasks.map(fromTask), ...assignments.filter((a) => a.status === "open").map(fromAssignment)];
    },
  });
  if (isLoading) return <Loading />;
  return (
    <ScrollView contentContainerStyle={{ padding: 16, gap: 14, flexGrow: 1 }} keyboardShouldPersistTaps="handled"
                refreshControl={<RefreshControl refreshing={isRefetching} onRefresh={() => void refetch()} />}>
      {error && <Notice tone="bad" icon="alert-circle">{(error as Error).message}</Notice>}
      {data?.length === 0 && <Empty icon="checkmark-done" title={t("Rien à traiter")} detail={t("Les documents à valider apparaîtront ici.")} />}
      {data?.map((item) => <Task key={item.key} item={item} />)}
    </ScrollView>
  );
}

function Task({ item }: { item: Item }) {
  const router = useRouter();
  const qc = useQueryClient();
  const [asking, setAsking] = useState<Item["actions"][number] | null>(null);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const decide = async (decision: string) => {
    setBusy(true);
    setError(null);
    try {
      await api(item.path, { method: "POST", body: { decision, comment: comment.trim() || null } });
      await qc.invalidateQueries({ queryKey: ["tasks"] });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card>
      <Row icon="document-text" title={item.title} detail={item.detail} onPress={item.documentId ? () => router.push(`/document/${item.documentId}`) : undefined} />
      <Line />
      <View style={{ padding: 14, gap: 12 }}>
        {item.note && <Text variant="small">{item.note}</Text>}
        {asking && <Field label={asking.decision === "commented" ? t("Votre avis") : t("Motif")} value={comment} onChangeText={setComment} multiline autoFocus />}
        {error && <Notice tone="bad" icon="alert-circle">{error}</Notice>}
        <View style={{ flexDirection: "row", gap: 10 }}>
          {asking ? (
            <>
              <Button style={{ flex: 1 }} kind="secondary" label={t("Annuler")} disabled={busy} onPress={() => setAsking(null)} />
              <Button style={{ flex: 1 }} label={asking.label} loading={busy} disabled={!comment.trim()} onPress={() => void decide(asking.decision)} />
            </>
          ) : item.actions.map((a) => (
            <Button key={a.decision} style={{ flex: 1 }} kind={a.primary ? "primary" : "danger"} label={a.label} loading={busy && a.primary} disabled={busy}
                    onPress={() => (a.comment ? setAsking(a) : void decide(a.decision))} />
          ))}
        </View>
      </View>
    </Card>
  );
}
