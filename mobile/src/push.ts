import Constants from "expo-constants";
import * as Device from "expo-device";
import * as Notifications from "expo-notifications";
import { Platform } from "react-native";
import { api } from "./api";
import { t } from "./i18n";

if (Platform.OS !== "web") {
  Notifications.setNotificationHandler({
    // App open: the approval screen shows by itself, no banner on top of it.
    handleNotification: async () => ({ shouldShowBanner: false, shouldShowList: false, shouldPlaySound: true, shouldSetBadge: false }),
  });
}

/** "unavailable": this build has no Expo project yet (see README); requests still show when the app is open. */
export type PushState = "on" | "denied" | "unavailable";

export async function registerPush(): Promise<PushState> {
  const projectId = Constants.expoConfig?.extra?.eas?.projectId as string | undefined;
  if (Platform.OS === "web" || !Device.isDevice || !projectId) return "unavailable";
  if (Platform.OS === "android") {
    await Notifications.setNotificationChannelAsync("connexions", {
      name: t("Connexions à valider"), importance: Notifications.AndroidImportance.MAX,
      lockscreenVisibility: Notifications.AndroidNotificationVisibility.PRIVATE,
    });
  }
  let { granted, canAskAgain } = await Notifications.getPermissionsAsync();
  if (!granted && canAskAgain) ({ granted } = await Notifications.requestPermissionsAsync());
  if (!granted) return "denied";
  try {
    const { data } = await Notifications.getExpoPushTokenAsync({ projectId });
    await api("/auth/mobile/push-token", { method: "PUT", body: { token: data } });
    return "on";
  } catch {
    return "unavailable";
  }
}

/** Calls back when an alert arrives or is tapped. */
export function onAlert(run: () => void): () => void {
  if (Platform.OS === "web") return () => undefined;
  const subs = [Notifications.addNotificationReceivedListener(run), Notifications.addNotificationResponseReceivedListener(run)];
  return () => subs.forEach((s) => s.remove());
}
