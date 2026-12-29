import * as SecureStore from "expo-secure-store";
import { Platform } from "react-native";

/**
 * Keychain (iOS) / Keystore (Android). Never synced to another phone: an enrolled phone is one physical phone.
 * The web build only serves development and tests: it keeps the values for the life of the tab.
 */
const OPTIONS: SecureStore.SecureStoreOptions = { keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY };
const web = Platform.OS === "web";

export async function read(key: string): Promise<string | null> {
  return web ? sessionStorage.getItem(key) : SecureStore.getItemAsync(key, OPTIONS);
}

export async function write(key: string, value: string | null): Promise<void> {
  if (web) { if (value === null) sessionStorage.removeItem(key); else sessionStorage.setItem(key, value); return; }
  if (value === null) await SecureStore.deleteItemAsync(key, OPTIONS);
  else await SecureStore.setItemAsync(key, value, OPTIONS);
}
