import { getLocales } from "expo-localization";
import { en } from "./en";

/** Same rule as the website: the French text is the key; English comes from en.ts. The phone's language decides. */
const english = getLocales()[0]?.languageCode === "en";
export const locale = english ? "en-GB" : "fr-FR";

export function t(fr: string, vars?: Record<string, string | number>): string {
  let out = english ? en[fr] ?? fr : fr;
  for (const [k, v] of Object.entries(vars ?? {})) out = out.split(`{${k}}`).join(String(v));
  return english ? out : out.replace(/ ([:?!»])/g, "\u00a0$1").replace(/« /g, "«\u00a0"); // no orphan punctuation
}
