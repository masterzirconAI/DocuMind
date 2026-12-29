import { locale, t } from "./i18n";

export const date = (iso: string) => new Date(iso).toLocaleDateString(locale, { day: "numeric", month: "short", year: "numeric" });

export function size(bytes: number): string {
  if (bytes < 1024) return `${bytes} ${t("o")}`;
  const units = [t("Ko"), t("Mo"), t("Go")];
  let v = bytes / 1024, i = 0;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return `${v.toLocaleString(locale, { maximumFractionDigits: 1 })} ${units[i]}`;
}

/** "Chrome · Windows" out of a browser's user agent. */
export function browser(ua: string | null): string {
  if (!ua) return t("Navigateur inconnu");
  const name = /Edg\//.test(ua) ? "Edge" : /OPR\//.test(ua) ? "Opera" : /Firefox\/|FxiOS/.test(ua) ? "Firefox"
    : /Chrome\/|CriOS/.test(ua) ? "Chrome" : /Safari\//.test(ua) ? "Safari" : t("Navigateur");
  const os = /iPhone|iPad/.test(ua) ? "iOS" : /Android/.test(ua) ? "Android" : /Windows/.test(ua) ? "Windows"
    : /Mac OS X/.test(ua) ? "macOS" : /Linux/.test(ua) ? "Linux" : null;
  return os ? `${name} · ${os}` : name;
}

export function status(s: string): string {
  return ({ uploaded: t("Reçu"), processing: t("En traitement"), pending_validation: t("À valider"), published: t("Publié"),
            rejected: t("Rejeté"), archived: t("Archivé"), failed: t("En erreur") } as Record<string, string>)[s] ?? s;
}
