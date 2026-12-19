import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

vi.mock("@/i18n", async (orig) => ({ ...(await orig<typeof import("@/i18n")>()), setLang: vi.fn() }));
import { setLang } from "@/i18n";
import { LanguageSwitch } from "@/features/LanguageSwitch";

describe("LanguageSwitch", () => {
  it("marks the current language and asks to switch", () => {
    render(<LanguageSwitch />);
    expect(screen.getByTestId("lang-fr")).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByTestId("lang-en"));
    expect(setLang).toHaveBeenCalledWith("en");
  });
});
