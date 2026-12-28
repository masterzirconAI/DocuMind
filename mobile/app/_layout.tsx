import { focusManager, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Stack } from "expo-router";
import * as SplashScreen from "expo-splash-screen";
import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect, useRef, useState } from "react";
import { AppState, View } from "react-native";
import { SafeAreaProvider } from "react-native-safe-area-context";
import { ApiError, hasSession, renew } from "@/api";
import { Approvals } from "@/Approvals";
import { clearOpenedFiles } from "@/files";
import { t } from "@/i18n";
import { confirmIdentity } from "@/identity";
import { registerPush } from "@/push";
import { useSession } from "@/session";
import { Button, Empty, useColors } from "@/ui";

void SplashScreen.preventAutoHideAsync();
/** Away longer than this: the phone's owner is asked again. */
const LOCK_AFTER_MS = 60_000;

const client = new QueryClient({
  defaultOptions: { queries: { staleTime: 30_000, retry: (n, e) => n < 2 && !(e instanceof ApiError && e.status >= 400 && e.status < 500) } },
});

export default function Layout() {
  const c = useColors();
  const { session, unlocked, setUnlocked } = useSession();
  const [boot, setBoot] = useState<"loading" | "ready" | "offline">("loading");
  const away = useRef<number | null>(null);
  const signedIn = !!session;
  const account = session ? `${session.user.id}:${session.tenant?.id}` : null;

  const start = useCallback(async () => {
    setBoot("loading");
    try {
      if (await hasSession()) await renew();
      setBoot("ready");
    } catch {
      setBoot("offline");
    } finally {
      void SplashScreen.hideAsync();
    }
  }, []);
  const unlock = useCallback(async () => {
    if (await confirmIdentity(t("Déverrouiller Doctasens AI"))) setUnlocked(true);
  }, [setUnlocked]);

  useEffect(() => { clearOpenedFiles(); void start(); }, [start]);
  useEffect(() => { if (signedIn && !unlocked) void unlock(); }, [signedIn, unlocked, unlock]);
  useEffect(() => { if (signedIn && unlocked) void registerPush(); }, [signedIn, unlocked]);
  useEffect(() => { client.clear(); }, [account]); // another person or organisation: nothing carries over
  useEffect(() => {
    const sub = AppState.addEventListener("change", (state) => {
      focusManager.setFocused(state === "active");
      if (state === "background") away.current = Date.now();
      if (state === "active") {
        if (away.current && Date.now() - away.current > LOCK_AFTER_MS) setUnlocked(false);
        away.current = null;
      }
    });
    return () => sub.remove();
  }, [setUnlocked]);

  const open = signedIn && unlocked;
  return (
    <SafeAreaProvider>
      <QueryClientProvider client={client}>
        <StatusBar style="auto" />
        {boot === "loading" ? <View style={{ flex: 1, backgroundColor: c.bg }} />
          : boot === "offline" || (signedIn && !unlocked) ? (
            <View style={{ flex: 1, backgroundColor: c.bg, justifyContent: "center", padding: 24 }}>
              <View><Empty icon={boot === "offline" ? "cloud-offline" : "lock-closed"}
                           title={boot === "offline" ? t("Connexion impossible") : t("Doctasens AI est verrouillé")}
                           detail={boot === "offline" ? t("Vérifiez votre réseau, puis réessayez.") : undefined} /></View>
              <Button label={boot === "offline" ? t("Réessayer") : t("Déverrouiller")} onPress={() => void (boot === "offline" ? start() : unlock())} />
            </View>
          ) : (
            <Stack screenOptions={{ headerStyle: { backgroundColor: c.card }, headerTintColor: c.text, contentStyle: { backgroundColor: c.bg }, headerBackButtonDisplayMode: "minimal" }}>
              <Stack.Protected guard={open}>
                <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
                <Stack.Screen name="document/[id]" options={{ title: t("Document") }} />
              </Stack.Protected>
              <Stack.Protected guard={!open}>
                <Stack.Screen name="sign-in" options={{ headerShown: false }} />
              </Stack.Protected>
              <Stack.Screen name="sso" options={{ headerShown: false }} />
            </Stack>
          )}
        {open && <Approvals />}
      </QueryClientProvider>
    </SafeAreaProvider>
  );
}
