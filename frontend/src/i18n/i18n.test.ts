import { describe, expect, it, vi } from "vitest";

describe("i18n", () => {
  it("translates to English, interpolates and falls back to French", async () => {
    vi.resetModules();
    localStorage.setItem("documind-lang", "en");
    const { t, lang, locale } = await import("@/i18n");
    expect(lang).toBe("en");
    expect(locale).toBe("en-GB");
    expect(t("Tableau de bord")).toBe("Dashboard");
    expect(t("{from}–{to} sur {total}", { from: 1, to: 6, total: 6 })).toBe("1–6 of 6");
    expect(t("Texte jamais traduit")).toBe("Texte jamais traduit");
    const { formatBytes } = await import("@/utils/format");
    expect(formatBytes(2048)).toBe("2.0 KB");
    localStorage.setItem("documind-lang", "fr");
    vi.resetModules();
  });

  it("keeps French by default", async () => {
    vi.resetModules();
    const { t, lang } = await import("@/i18n");
    expect(lang).toBe("fr");
    expect(t("Tableau de bord")).toBe("Tableau de bord");
    expect(t("Bonjour {name}", { name: "Claire" })).toBe("Bonjour Claire");
  });
});
