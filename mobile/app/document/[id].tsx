import { useQuery } from "@tanstack/react-query";
import { useLocalSearchParams } from "expo-router";
import { useState } from "react";
import { ScrollView, View } from "react-native";
import { getDocument, openDocument } from "@/files";
import { date, size, status } from "@/format";
import { t } from "@/i18n";
import { useCan } from "@/session";
import { Button, Card, Line, Loading, Notice, Text } from "@/ui";

function shown(value: unknown, display: string | null): string {
  if (display) return display;
  if (value === null || value === undefined || value === "") return "-";
  if (typeof value === "boolean") return value ? t("Oui") : t("Non");
  return Array.isArray(value) ? value.join(", ") : typeof value === "object" ? JSON.stringify(value) : String(value);
}

export default function DocumentScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const can = useCan();
  const { data: doc, error } = useQuery({ queryKey: ["document", id], queryFn: () => getDocument(id) });
  const [busy, setBusy] = useState<"open" | "share" | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  if (error) return <View style={{ padding: 16 }}><Notice tone="bad" icon="alert-circle">{(error as Error).message}</Notice></View>;
  if (!doc) return <Loading />;

  const open = async (how: "open" | "share") => {
    setBusy(how);
    setFailure(null);
    try { await openDocument(doc, how === "share"); }
    catch { setFailure(t("Ce document n'a pas pu être ouvert. Réessayez.")); }
    finally { setBusy(null); }
  };
  const facts: [string, string][] = [
    [t("Type"), doc.document_type?.name ?? t("Non classé")], [t("Statut"), status(doc.status)], [t("Ajouté le"), date(doc.created_at)],
    ...(doc.owner_name ? [[t("Déposé par"), doc.owner_name] as [string, string]] : []),
    [t("Fichier"), `${doc.file_name} · ${size(doc.file_size)}`],
    ...(doc.tags.length ? [[t("Étiquettes"), doc.tags.join(", ")] as [string, string]] : []),
  ];
  return (
    <ScrollView contentContainerStyle={{ padding: 16, gap: 16 }}>
      <Text variant="title" testID="document-title">{doc.title}</Text>
      {can("document:download") && (
        <View style={{ flexDirection: "row", gap: 10 }}>
          <Button style={{ flex: 1 }} icon="eye" label={t("Ouvrir")} loading={busy === "open"} disabled={!!busy} onPress={() => void open("open")} />
          <Button style={{ flex: 1 }} kind="secondary" icon="share-outline" label={t("Partager")} loading={busy === "share"} disabled={!!busy} onPress={() => void open("share")} />
        </View>
      )}
      {failure && <Notice tone="bad" icon="alert-circle">{failure}</Notice>}
      <Facts rows={facts} />
      {doc.metadata.length > 0 && (
        <View style={{ gap: 8 }}>
          <Text variant="heading">{t("Informations extraites")}</Text>
          <Facts rows={doc.metadata.map((m) => [m.display_name, m.sensitive ? "••••••" : shown(m.value, m.display_value)])} />
        </View>
      )}
    </ScrollView>
  );
}

function Facts({ rows }: { rows: [string, string][] }) {
  return (
    <Card>
      {rows.map(([label, value], i) => (
        <View key={`${label}-${i}`}>
          {i > 0 && <Line />}
          <View style={{ flexDirection: "row", gap: 12, padding: 14 }}>
            <Text variant="small" tone="muted" style={{ width: 110 }}>{label}</Text>
            <Text variant="small" style={{ flex: 1 }} selectable>{value}</Text>
          </View>
        </View>
      ))}
    </Card>
  );
}
