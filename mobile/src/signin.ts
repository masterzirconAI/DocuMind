import * as Crypto from "expo-crypto";
import * as Device from "expo-device";
import * as WebBrowser from "expo-web-browser";
import { Platform } from "react-native";
import { anonymous, API_URL, ApiError, keep, knownDevice } from "./api";
import { t } from "./i18n";
import type { PendingEnrolment, Session } from "./types";

const thisPhone = async () => ({
  name: Device.deviceName ?? Device.modelName ?? t("Mon téléphone"),
  platform: Platform.OS === "ios" || Platform.OS === "android" ? Platform.OS : "web",
  ...(await knownDevice()),
});

/** Null once signed in; otherwise the number to pick on a phone that is already trusted. */
async function enter(answer: Session | PendingEnrolment): Promise<PendingEnrolment | null> {
  if ("approval_required" in answer) return answer;
  await keep(answer);
  return null;
}

export async function withPassword(email: string, password: string) {
  return enter(await anonymous<Session | PendingEnrolment>("/auth/mobile/login", { email, password, device: await thisPhone() }));
}

export async function finishEnrolment(approval_token: string) {
  await keep(await anonymous<Session>("/auth/mobile/approval/complete", { approval_token, device: await thisPhone() }));
}

const REASONS: Record<string, () => string> = {
  sso_no_account: () => t("Aucun compte n'existe pour cette adresse. Demandez une invitation à votre administrateur."),
  sso_email_unverified: () => t("Votre fournisseur n'a pas confirmé cette adresse e-mail."),
  account_disabled: () => t("Ce compte est désactivé."),
  no_tenant: () => t("Votre compte n'est rattaché à aucune organisation active."),
  demo_expired: () => t("Votre démo gratuite est terminée."),
};

const base64url = (b64: string) => b64.replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

/** Google or Microsoft, in the system browser. PKCE: only this app can use the code that comes back. */
export async function withProvider(provider: string, email: string) {
  const verifier = Array.from(Crypto.getRandomBytes(32), (b) => b.toString(16).padStart(2, "0")).join("");
  const challenge = base64url(await Crypto.digestStringAsync(Crypto.CryptoDigestAlgorithm.SHA256, verifier, { encoding: Crypto.CryptoEncoding.BASE64 }));
  const hint = email.includes("@") ? `&email=${encodeURIComponent(email)}` : "";
  const r = await WebBrowser.openAuthSessionAsync(`${API_URL}/auth/sso/${provider}/start?app_challenge=${challenge}${hint}`, "doctasens://sso");
  if (r.type !== "success") return undefined; // closed by the person
  const q = new URLSearchParams(r.url.split("?")[1]?.split("#")[0] ?? "");
  const code = q.get("code");
  if (!code) {
    const reason = q.get("reason") ?? "";
    if (reason === "sso_cancelled") return undefined;
    throw new ApiError(403, reason, REASONS[reason]?.() ?? t("La connexion externe a échoué. Réessayez."));
  }
  return enter(await anonymous<Session | PendingEnrolment>("/auth/mobile/sso/exchange", { code, verifier, device: await thisPhone() }));
}
