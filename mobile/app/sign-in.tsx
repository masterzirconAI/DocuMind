import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Image, KeyboardAvoidingView, Linking, Platform, ScrollView, StyleSheet, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { anonymous, API_URL, ApiError } from "@/api";
import { t } from "@/i18n";
import { phoneIsProtected } from "@/identity";
import { useSession } from "@/session";
import { finishEnrolment, withPassword, withProvider } from "@/signin";
import type { ApprovalStatus, PendingEnrolment } from "@/types";
import { Button, Empty, Field, Notice, Text, useColors } from "@/ui";

interface Provider { id: string; label: string; enabled: boolean }

export default function SignIn() {
  const c = useColors();
  const setUnlocked = useSession((s) => s.setUnlocked);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<PendingEnrolment | null>(null);
  const providers = useQuery({ queryKey: ["providers"], queryFn: () => anonymous<Provider[]>("/auth/sso/providers") });
  const enabled = providers.data?.filter((p) => p.enabled) ?? [];

  const run = async (enter: () => Promise<PendingEnrolment | null | undefined>) => {
    setBusy(true);
    setError(null);
    try {
      if (!(await phoneIsProtected())) {
        setError(t("Protégez d'abord ce téléphone par un code, une empreinte ou un visage (Réglages) : il servira à valider vos connexions."));
        return;
      }
      const waiting = await enter();
      if (waiting) setPending(waiting);
      else if (waiting === null) setUnlocked(true);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: c.bg }}>
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
        <ScrollView contentContainerStyle={s.page} keyboardShouldPersistTaps="handled">
          <Image source={require("../assets/icon.png")} style={s.logo} accessibilityIgnoresInvertColors />
          {pending ? <Waiting pending={pending} onBack={() => setPending(null)} onDone={() => setUnlocked(true)} /> : (
            <>
              <View style={{ gap: 6 }}>
                <Text variant="title">Doctasens AI</Text>
                <Text tone="muted">{t("Connectez-vous avec le compte que vous utilisez sur le site.")}</Text>
              </View>
              <Field label={t("E-mail ou identifiant")} testID="email" value={email} onChangeText={setEmail} autoCapitalize="none" autoCorrect={false}
                     keyboardType="email-address" autoComplete="username" textContentType="username" placeholder="vous@entreprise.fr" />
              <Field label={t("Mot de passe")} testID="password" value={password} onChangeText={setPassword} secureTextEntry autoComplete="current-password"
                     textContentType="password" returnKeyType="go" onSubmitEditing={() => email && password && void run(() => withPassword(email, password))} />
              {error && <Notice tone="bad" icon="alert-circle">{error}</Notice>}
              <Button label={t("Se connecter")} testID="submit" loading={busy} disabled={!email.trim() || !password} onPress={() => void run(() => withPassword(email, password))} />
              {enabled.map((p) => (
                <Button key={p.id} kind="secondary" icon={p.id === "google" ? "logo-google" : "logo-microsoft"} disabled={busy}
                        label={t("Continuer avec {name}", { name: p.label })} onPress={() => void run(() => withProvider(p.id, email.trim().toLowerCase()))} />
              ))}
              <Text variant="small" tone="brand" accessibilityRole="link" style={{ textAlign: "center", padding: 8 }}
                    onPress={() => void Linking.openURL(`${API_URL.replace(/\/api\/v1$/, "")}/login`)}>{t("Mot de passe oublié ?")}</Text>
            </>
          )}
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

/** Another phone is already trusted on this account: it must accept this one. */
function Waiting({ pending, onBack, onDone }: { pending: PendingEnrolment; onBack: () => void; onDone: () => void }) {
  const c = useColors();
  const [status, setStatus] = useState<ApprovalStatus>("pending");
  useEffect(() => {
    let stop = false;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const r = await anonymous<{ status: ApprovalStatus }>("/auth/mobile/approval/status", { approval_token: pending.approval_token });
        if (stop) return;
        if (r.status === "approved") { await finishEnrolment(pending.approval_token); onDone(); return; }
        if (r.status !== "pending") { setStatus(r.status); return; }
      } catch (e) {
        if (stop) return;
        if (e instanceof ApiError && e.status >= 400 && e.status < 500) { setStatus("expired"); return; }
      }
      timer = setTimeout(() => void poll(), 2000);
    };
    void poll();
    return () => { stop = true; clearTimeout(timer); };
  }, [pending, onDone]);

  if (status !== "pending") {
    return (
      <>
        <Empty icon={status === "denied" ? "close-circle" : "hourglass"} title={status === "denied" ? t("Téléphone refusé") : t("La demande a expiré")} />
        <Button label={t("Réessayer")} onPress={onBack} />
      </>
    );
  }
  return (
    <>
      <Text variant="title">{t("Validez sur votre autre téléphone")}</Text>
      <Text tone="muted">{t("Ouvrez Doctasens AI sur le téléphone déjà associé à votre compte et choisissez ce nombre :")}</Text>
      <View style={[s.number, { backgroundColor: c.brandSoft }]}><Text tone="brand" testID="enrol-number" style={s.digits}>{pending.number}</Text></View>
      <Text variant="small" tone="muted">{t("Téléphone perdu ? Votre administrateur peut le dissocier.")}</Text>
      <Button kind="secondary" label={t("Annuler")} onPress={onBack} />
    </>
  );
}

const s = StyleSheet.create({
  page: { flexGrow: 1, justifyContent: "center", padding: 24, gap: 18, width: "100%", maxWidth: 480, alignSelf: "center" },
  logo: { width: 68, height: 68, borderRadius: 18 },
  number: { alignItems: "center", borderRadius: 20, paddingVertical: 24 },
  digits: { fontSize: 56, lineHeight: 64, fontWeight: "800", letterSpacing: 4 },
});
