import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { AppState, Modal, Pressable, ScrollView, StyleSheet, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { api, ApiError } from "./api";
import { browser } from "./format";
import { t } from "./i18n";
import { confirmIdentity } from "./identity";
import { onAlert } from "./push";
import type { Approval } from "./types";
import { Button, Card, Icon, Line, Notice, Row, Text, useColors } from "./ui";

type Outcome = "approved" | "denied" | "wrong_number";
const VIA: Record<string, string> = { google: "Google", microsoft: "Microsoft" };

/** Sign-ins waiting for this phone. Shown over whatever screen is open, as soon as one arrives. */
export function Approvals() {
  const qc = useQueryClient();
  const [active, setActive] = useState(AppState.currentState !== "background");
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [closed, setClosed] = useState<string[]>([]);
  const { data } = useQuery({
    queryKey: ["approvals"], queryFn: () => api<Approval[]>("/auth/mobile/approvals"),
    refetchInterval: active ? 3000 : false, staleTime: 0, gcTime: 0,
  });

  useEffect(() => {
    const refresh = () => void qc.invalidateQueries({ queryKey: ["approvals"] });
    const sub = AppState.addEventListener("change", (s) => { setActive(s === "active"); if (s === "active") refresh(); });
    const off = onAlert(refresh);
    return () => { sub.remove(); off(); };
  }, [qc]);

  const request = data?.find((a) => !closed.includes(a.id));
  const visible = !!request || !!outcome;
  return (
    <Modal visible={visible} animationType="slide" onRequestClose={() => setOutcome(null)}>
      {outcome ? <Result outcome={outcome} onClose={() => setOutcome(null)} />
        : request && <Request key={request.id} request={request} onDone={(o) => { setClosed((c) => [...c, request.id]); setOutcome(o); }} />}
    </Modal>
  );
}

function Request({ request, onDone }: { request: Approval; onDone: (o: Outcome | null) => void }) {
  const c = useColors();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [left, setLeft] = useState(request.expires_in);
  useEffect(() => {
    const timer = setInterval(() => setLeft((v) => Math.max(0, v - 1)), 1000);
    return () => clearInterval(timer);
  }, []);
  useEffect(() => { if (left === 0) onDone(null); }, [left]); // eslint-disable-line react-hooks/exhaustive-deps

  const decide = async (number: number | null) => {
    setBusy(true);
    setError(null);
    try {
      if (number !== null && !(await confirmIdentity(t("Confirmez que c'est bien vous")))) return;
      const r = await api<{ status: Outcome }>(`/auth/mobile/approvals/${request.id}/decision`, { method: "POST", body: { approve: number !== null, number } });
      onDone(r.status);
    } catch (e) {
      if (e instanceof ApiError && e.code === "approval_closed") onDone(null);
      else setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const phone = request.kind === "device";
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: c.bg }}>
      <ScrollView contentContainerStyle={s.page} testID="approval-request">
        <View style={[s.badge, { backgroundColor: c.brandSoft }]}><Icon name="shield-checkmark" size={32} tone="brand" /></View>
        <Text variant="title" style={s.center}>{phone ? t("Ajouter un nouveau téléphone ?") : t("Vous connectez-vous au site ?")}</Text>
        <Text tone="muted" style={s.center}>{t("Choisissez le nombre affiché sur l'écran de connexion.")}</Text>
        <View style={s.choices}>
          {request.choices.map((n) => (
            <Pressable key={n} testID={`choice-${n}`} accessibilityRole="button" accessibilityLabel={String(n)} disabled={busy} onPress={() => void decide(n)}
                       style={({ pressed }) => [s.choice, { backgroundColor: pressed ? c.brandSoft : c.card, borderColor: c.brand, opacity: busy ? 0.5 : 1 }]}>
              <Text variant="title" tone="brand" style={{ fontVariant: ["tabular-nums"] }}>{n}</Text>
            </Pressable>
          ))}
        </View>
        {error && <Notice tone="bad" icon="alert-circle">{error}</Notice>}
        <Card style={{ alignSelf: "stretch" }}>
          <Row icon={phone ? "phone-portrait" : "desktop"} title={phone ? request.device_name ?? t("Téléphone") : browser(request.user_agent)}
               detail={VIA[request.via] ? t("Compte {name}", { name: VIA[request.via] }) : t("Mot de passe correct")} />
          <Line />
          <Row icon="location" title={request.ip_address ?? t("Adresse inconnue")} detail={t("Adresse réseau de la demande")} />
          {request.tenant_name && <><Line /><Row icon="business" title={request.tenant_name} /></>}
        </Card>
        <Button kind="danger" icon="close-circle" label={t("Ce n'est pas moi, refuser")} disabled={busy} onPress={() => void decide(null)} style={{ alignSelf: "stretch" }} testID="deny" />
        <Text variant="small" tone="muted">{t("Expire dans {n} s", { n: left })}</Text>
      </ScrollView>
    </SafeAreaView>
  );
}

function Result({ outcome, onClose }: { outcome: Outcome; onClose: () => void }) {
  const c = useColors();
  const ok = outcome === "approved";
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: c.bg }}>
      <View style={[s.page, { flex: 1, justifyContent: "center" }]} testID={`outcome-${outcome}`}>
        <View style={[s.badge, { backgroundColor: ok ? c.okSoft : c.badSoft }]}><Icon name={ok ? "checkmark-circle" : "close-circle"} size={36} tone={ok ? "ok" : "bad"} /></View>
        <Text variant="title" style={s.center}>{ok ? t("Connexion validée") : t("Connexion refusée")}</Text>
        <Text tone="muted" style={s.center}>
          {ok ? t("Vous pouvez revenir à l'écran de connexion.")
            : outcome === "wrong_number" ? t("Le nombre ne correspondait pas. Si c'était bien vous, recommencez la connexion.")
            : t("Si vous n'êtes pas à l'origine de cette demande, quelqu'un connaît votre mot de passe : changez-le dans Compte.")}
        </Text>
        <Button label={t("Fermer")} onPress={onClose} style={{ alignSelf: "stretch" }} testID="close-outcome" />
      </View>
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  page: { padding: 24, gap: 18, alignItems: "center", width: "100%", maxWidth: 520, alignSelf: "center" },
  center: { textAlign: "center" },
  badge: { width: 68, height: 68, borderRadius: 34, alignItems: "center", justifyContent: "center" },
  choices: { flexDirection: "row", gap: 12, alignSelf: "stretch" },
  choice: { flex: 1, minHeight: 84, borderRadius: 18, borderWidth: 2, alignItems: "center", justifyContent: "center" },
});
