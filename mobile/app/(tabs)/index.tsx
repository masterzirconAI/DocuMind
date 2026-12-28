import { keepPreviousData, useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import * as DocumentPicker from "expo-document-picker";
import * as ImagePicker from "expo-image-picker";
import { useRouter } from "expo-router";
import { useEffect, useState } from "react";
import { FlatList, RefreshControl, StyleSheet, TextInput, View } from "react-native";
import { api } from "@/api";
import { photoName, uploadDocument, type Picked } from "@/files";
import { date, size, status } from "@/format";
import { t } from "@/i18n";
import { useCan, useSession } from "@/session";
import type { Doc, Page } from "@/types";
import { Button, Empty, Icon, Line, Loading, Notice, Row, useColors, type IconName } from "@/ui";

const icon = (d: Doc): IconName => d.mime_type.startsWith("image/") ? "image" : d.mime_type.startsWith("video/") ? "videocam"
  : /xls|csv/.test(d.extension) ? "grid" : "document-text";

export default function Documents() {
  const c = useColors();
  const can = useCan();
  const router = useRouter();
  const qc = useQueryClient();
  const serviceId = useSession((s) => s.serviceId);
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useEffect(() => { const timer = setTimeout(() => setQ(text.trim()), 350); return () => clearTimeout(timer); }, [text]);

  const list = useInfiniteQuery({
    queryKey: ["documents", serviceId, q], placeholderData: keepPreviousData, initialPageParam: 1,
    queryFn: ({ pageParam }) => api<Page<Doc>>("/documents", { query: { q: q || undefined, page: pageParam, page_size: 25, sort: q ? "relevance" : "created_at" } }),
    getNextPageParam: (last) => (last.page * last.page_size < last.total ? last.page + 1 : undefined),
  });
  const docs = list.data?.pages.flatMap((p) => p.items) ?? [];

  const send = async (pick: () => Promise<Picked | null>) => {
    setNote(null);
    try {
      const picked = await pick();
      if (!picked) return;
      setBusy(true);
      const doc = await uploadDocument(picked);
      setNote({ tone: "ok", text: t("« {name} » est déposé. L'analyse est en cours.", { name: doc.title }) });
      await qc.invalidateQueries({ queryKey: ["documents"] });
    } catch (e) {
      setNote({ tone: "bad", text: (e as Error).message });
    } finally {
      setBusy(false);
    }
  };
  const photo = async (): Promise<Picked | null> => {
    const allowed = await ImagePicker.requestCameraPermissionsAsync();
    if (!allowed.granted) throw new Error(t("Autorisez l'appareil photo dans les réglages du téléphone."));
    const r = await ImagePicker.launchCameraAsync({ mediaTypes: ["images"], quality: 0.85 });
    return r.canceled ? null : { uri: r.assets[0].uri, name: photoName(), type: r.assets[0].mimeType ?? "image/jpeg" };
  };
  const file = async (): Promise<Picked | null> => {
    const r = await DocumentPicker.getDocumentAsync({ copyToCacheDirectory: true });
    if (r.canceled) return null;
    const a = r.assets[0];
    return { uri: a.uri, name: a.name, type: a.mimeType ?? "application/octet-stream", file: a.file };
  };

  return (
    <View style={{ flex: 1 }}>
      <View style={s.top}>
        <View style={[s.search, { backgroundColor: c.card, borderColor: c.line }]}>
          <Icon name="search" size={18} />
          <TextInput testID="search" value={text} onChangeText={setText} placeholder={t("Titre, contenu, fournisseur…")} placeholderTextColor={c.muted}
                     accessibilityLabel={t("Rechercher")} autoCorrect={false} returnKeyType="search" clearButtonMode="while-editing"
                     style={{ flex: 1, color: c.text, fontSize: 16, minHeight: 46 }} />
        </View>
        {can("document:create") && (
          <View style={{ flexDirection: "row", gap: 10 }}>
            <Button style={{ flex: 1 }} icon="camera" label={t("Photographier")} loading={busy} onPress={() => void send(photo)} />
            <Button style={{ flex: 1 }} kind="secondary" icon="cloud-upload" label={t("Importer")} disabled={busy} onPress={() => void send(file)} testID="import" />
          </View>
        )}
        {note && <Notice tone={note.tone} icon={note.tone === "ok" ? "checkmark-circle" : "alert-circle"}>{note.text}</Notice>}
        {list.isError && <Notice tone="bad" icon="alert-circle">{(list.error as Error).message}</Notice>}
      </View>
      {list.isLoading ? <Loading /> : (
        <FlatList data={docs} keyExtractor={(d) => d.id} ItemSeparatorComponent={Line} style={{ backgroundColor: c.card }} contentContainerStyle={{ flexGrow: 1 }}
                  keyboardShouldPersistTaps="handled" onEndReached={() => list.hasNextPage && !list.isFetchingNextPage && void list.fetchNextPage()}
                  refreshControl={<RefreshControl refreshing={list.isRefetching && !list.isFetchingNextPage} onRefresh={() => void list.refetch()} />}
                  ListEmptyComponent={list.isError ? undefined : <Empty icon="folder-open" title={q ? t("Aucun résultat") : t("Aucun document")}
                                             detail={q ? t("Essayez avec moins de mots.") : t("Photographiez ou importez un premier document.")} />}
                  renderItem={({ item }) => (
                    <Row testID="document-row" icon={icon(item)} title={item.title} onPress={() => router.push(`/document/${item.id}`)}
                         detail={[item.document_type?.name, status(item.status), date(item.created_at), size(item.file_size)].filter(Boolean).join(" · ")} />
                  )} />
      )}
    </View>
  );
}

const s = StyleSheet.create({
  top: { padding: 16, gap: 12 },
  search: { flexDirection: "row", alignItems: "center", gap: 8, borderWidth: 1, borderRadius: 12, paddingHorizontal: 12 },
});
