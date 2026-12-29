import * as LocalAuthentication from "expo-local-authentication";
import { Platform } from "react-native";
import { t } from "./i18n";

/** The phone is locked by a code, a fingerprint or a face: without it, anyone holding it could approve a sign-in. */
export async function phoneIsProtected(): Promise<boolean> {
  if (Platform.OS === "web") return true;
  return (await LocalAuthentication.getEnrolledLevelAsync()) !== LocalAuthentication.SecurityLevel.NONE;
}

export async function confirmIdentity(reason: string): Promise<boolean> {
  if (Platform.OS === "web") return true;
  const r = await LocalAuthentication.authenticateAsync({ promptMessage: reason, cancelLabel: t("Annuler"), disableDeviceFallback: false });
  return r.success;
}
