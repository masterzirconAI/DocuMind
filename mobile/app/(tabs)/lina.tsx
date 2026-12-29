import { useRouter } from "expo-router";
import { type ComponentRef, useRef, useState } from "react";
import { ActivityIndicator, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, TextInput, View } from "react-native";
import { api } from "@/api";
import { t } from "@/i18n";
import type { LinaMessage } from "@/types";
import { Empty, Icon, Notice, Text, useColors } from "@/ui";

export default function Lina() {
  const c = useColors();
  const router = useRouter();
  const scroll = useRef<ComponentRef<typeof ScrollView>>(null);
  const [conversation, setConversation] = useState<string | null>(null);
  const [messages, setMessages] = useState<LinaMessage[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const ask = async () => {
    const question = text.trim();
    if (question.length < 2 || busy) return;
    setBusy(true);
    setError(null);
    setText("");
    const mine: LinaMessage = { id: `q${messages.length}`, role: "user", content: question, citations: null };
    setMessages((m) => [...m, mine]);
    try {
      const r = await api<{ conversation: { id: string }; message: LinaMessage }>("/lina/ask", {
        method: "POST", body: { question, conversation_id: conversation }, timeout: 120_000,
      });
      setConversation(r.conversation.id);
      setMessages((m) => [...m, r.message]);
    } catch (e) {
      setError((e as Error).message);
      setMessages((m) => m.filter((x) => x !== mine));
      setText(question); // nothing typed is lost
    } finally {
      setBusy(false);
    }
  };

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined} keyboardVerticalOffset={96}>
      <ScrollView ref={scroll} contentContainerStyle={{ padding: 16, gap: 12, flexGrow: 1 }} onContentSizeChange={() => scroll.current?.scrollToEnd({ animated: true })}>
        {messages.length === 0 && <Empty icon="sparkles" title={t("Posez une question à vos documents")} detail={t("Lina répond à partir de vos documents et cite ses sources.")} />}
        {messages.map((m) => {
          const mine = m.role === "user";
          return (
            <View key={m.id} style={[s.bubble, mine ? { alignSelf: "flex-end", backgroundColor: c.brand } : { backgroundColor: c.card, borderColor: c.line, borderWidth: 1 }]}>
              <Text tone={mine ? "onBrand" : "text"} selectable>{m.content}</Text>
              {m.citations?.filter((x) => x.document_id).map((x, i) => (
                <Pressable key={i} accessibilityRole="link" onPress={() => router.push(`/document/${x.document_id}`)} style={s.source}>
                  <Icon name="document-text" size={15} tone="brand" />
                  <Text variant="small" tone="brand" style={{ flex: 1 }}>{x.title ?? t("Document")}{x.page_from ? `, p. ${x.page_from}` : ""}</Text>
                </Pressable>
              ))}
            </View>
          );
        })}
        {busy && <ActivityIndicator color={c.brand} style={{ alignSelf: "flex-start" }} />}
        {error && <Notice tone="bad" icon="alert-circle">{error}</Notice>}
      </ScrollView>
      <View style={[s.bar, { backgroundColor: c.card, borderTopColor: c.line }]}>
        <TextInput value={text} onChangeText={setText} multiline maxLength={2000} placeholder={t("Votre question")} accessibilityLabel={t("Votre question")}
                   placeholderTextColor={c.muted} style={[s.input, { color: c.text, borderColor: c.line, backgroundColor: c.bg }]} />
        <Pressable accessibilityRole="button" accessibilityLabel={t("Envoyer")} disabled={busy || text.trim().length < 2} onPress={() => void ask()}
                   style={[s.send, { backgroundColor: c.brand, opacity: busy || text.trim().length < 2 ? 0.4 : 1 }]}>
          <Icon name="arrow-up" tone="onBrand" size={22} />
        </Pressable>
      </View>
    </KeyboardAvoidingView>
  );
}

const s = StyleSheet.create({
  bubble: { borderRadius: 16, padding: 14, gap: 8, maxWidth: "90%", alignSelf: "flex-start" },
  source: { flexDirection: "row", gap: 6, alignItems: "center", minHeight: 32 },
  bar: { flexDirection: "row", gap: 10, padding: 12, borderTopWidth: StyleSheet.hairlineWidth, alignItems: "flex-end" },
  input: { flex: 1, minHeight: 46, maxHeight: 130, borderWidth: 1, borderRadius: 14, paddingHorizontal: 14, paddingVertical: 12, fontSize: 16 },
  send: { width: 46, height: 46, borderRadius: 23, alignItems: "center", justifyContent: "center" },
});
