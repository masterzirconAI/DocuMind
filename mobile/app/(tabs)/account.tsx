import { useQuery, useQueryClient } from "@tanstack/react-query";
import Constants from "expo-constants";
import { useState } from "react";
import { Alert, Linking, Platform, ScrollView, View } from "react-native";
import { api, API_URL, forgetThisPhone, renew, signOut } from "@/api";
import { date } from "@/format";
import { t } from "@/i18n";
import { confirmIdentity } from "@/identity";
import { registerPush } from "@/push";
import { useSession } from "@/session";
import type { Device, Service } from "@/types";
import { Button, Card, Field, Icon, Line, Notice, Row, Text } from "@/ui";

const SITE = API_URL.replace(/\/api\/v1$/, "");

function ask(title: string, detail: string, action: string): Promise<boolean> {
  if (Platform.OS === "web") return Promise.resolve(true);
  return new Promise((resolve) => Alert.alert(title, detail, [
    { text: t("Annuler"), style: "cancel", onPress: () => resolve(false) },
    { text: action, style: "destructive", onPress: () => resolve(true) },
  ], { cancelable: true, onDismiss: () => resolve(false) }));
}

export default function Account() {
  const qc = useQueryClient();
  const { session, serviceId, setService } = useSession();
  const [error, setError] = useState<string | null>(null);
  const [changing, setChanging] = useState(!!session?.user.must_change_password);
  const devices = useQuery({ queryKey: ["devices"], queryFn: () => api<Device[]>("/auth/devices") });
  const services = useQuery({ queryKey: ["services"], queryFn: () => api<Service[]>("/services/mine"), enabled: !!session?.tenant });
  const push = useQuery({ queryKey: ["push"], queryFn: registerPush, staleTime: 0 });
  if (!session) return null;

  const run = async (fn: () => Promise<unknown>) => {
    setError(null);
    try { await fn(); } catch (e) { setError((e as Error).message); }
  };
  const remove = (d: Device) => run(async () => {
    const last = devices.data?.length === 1;
    if (!(await ask(t("Retirer « {name} » ?", { name: d.name }),
                    last ? t("C'est votre dernier téléphone : vos connexions au site ne demanderont plus de validation.") : t("Il ne pourra plus valider vos connexions."),
                    t("Retirer")))) return;
    if (!(await confirmIdentity(t("Confirmez que c'est bien vous")))) return;
    if (d.current) await forgetThisPhone();
    else { await api(`/auth/devices/${d.id}`, { method: "DELETE" }); await qc.invalidateQueries({ queryKey: ["devices"] }); }
  });
  const chosen = <Icon name="checkmark-circle" tone="ok" />;

  return (
    <ScrollView contentContainerStyle={{ padding: 16, gap: 20 }} keyboardShouldPersistTaps="handled">
      <View>
        <Text variant="title">{session.user.full_name}</Text>
        <Text tone="muted">{session.user.email}</Text>
      </View>
      {error && <Notice tone="bad" icon="alert-circle">{error}</Notice>}

      <Section title={t("Validation des connexions")}>
        <Row icon="shield-checkmark" title={t("Ce téléphone valide vos connexions au site")} right={chosen} />
        {push.data === "denied" && <><Line /><Row icon="notifications-off" title={t("Les alertes sont désactivées")} detail={t("Touchez pour les autoriser. Sans elles, ouvrez l'application pour voir une demande.")} onPress={() => void Linking.openSettings()} /></>}
        {devices.data?.map((d) => (
          <View key={d.id}>
            <Line />
            <Row testID="device-row" icon="phone-portrait" title={d.name} onPress={() => void remove(d)} right={<Icon name="trash-outline" tone="bad" />}
                 detail={`${d.current ? `${t("Ce téléphone")} · ` : ""}${t("associé le {date}", { date: date(d.created_at) })}`} />
          </View>
        ))}
      </Section>

      {session.tenants.length > 1 && (
        <Section title={t("Organisation")}>
          {session.tenants.map((o, i) => (
            <View key={o.id}>{i > 0 && <Line />}
              <Row icon="business" title={o.name} right={o.id === session.tenant?.id ? chosen : undefined} onPress={o.id === session.tenant?.id ? undefined : () => void run(() => renew(o.id))} />
            </View>
          ))}
        </Section>
      )}
      {!!services.data?.length && (
        <Section title={t("Service")}>
          {[{ id: null, name: t("Toute l'organisation") }, ...services.data].map((o, i) => (
            <View key={o.id ?? "all"}>{i > 0 && <Line />}
              <Row icon={o.id ? "people" : "globe"} title={o.name} right={o.id === serviceId ? chosen : undefined} onPress={o.id === serviceId ? undefined : () => setService(o.id)} />
            </View>
          ))}
        </Section>
      )}

      <Section title={t("Sécurité")}>
        {changing ? <Password required={!!session.user.must_change_password} onClose={() => setChanging(false)} />
          : <Row icon="key" title={t("Changer le mot de passe")} onPress={() => setChanging(true)} />}
      </Section>
      <Section title={t("À propos")}>
        <Row icon="document-lock" title={t("Sécurité et données personnelles")} onPress={() => void Linking.openURL(`${SITE}/securite-rgpd`)} />
        <Line />
        <Row icon="information-circle" title={t("Version")} detail={Constants.expoConfig?.version} />
      </Section>
      <Button kind="danger" icon="log-out" label={t("Se déconnecter")} onPress={() => void signOut()} testID="sign-out" />
    </ScrollView>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return <View style={{ gap: 8 }}><Text variant="heading">{title}</Text><Card>{children}</Card></View>;
}

function Password({ required, onClose }: { required: boolean; onClose: () => void }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  const save = async () => {
    setBusy(true);
    setNote(null);
    try {
      await api("/auth/change-password", { method: "POST", body: { current_password: current, new_password: next } });
      setNote({ tone: "ok", text: t("Mot de passe modifié.") });
      setCurrent(""); setNext("");
      await renew();
    } catch (e) {
      setNote({ tone: "bad", text: (e as Error).message });
    } finally {
      setBusy(false);
    }
  };
  return (
    <View style={{ padding: 14, gap: 12 }}>
      {required && <Notice tone="warn" icon="warning">{t("Votre mot de passe est provisoire : choisissez le vôtre.")}</Notice>}
      <Field label={t("Mot de passe actuel")} value={current} onChangeText={setCurrent} secureTextEntry autoComplete="current-password" />
      <Field label={t("Nouveau mot de passe")} value={next} onChangeText={setNext} secureTextEntry autoComplete="new-password" />
      {note && <Notice tone={note.tone} icon={note.tone === "ok" ? "checkmark-circle" : "alert-circle"}>{note.text}</Notice>}
      <View style={{ flexDirection: "row", gap: 10 }}>
        <Button style={{ flex: 1 }} kind="secondary" label={t("Fermer")} onPress={onClose} />
        <Button style={{ flex: 1 }} label={t("Enregistrer")} loading={busy} disabled={!current || !next} onPress={() => void save()} />
      </View>
    </View>
  );
}
