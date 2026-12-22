import { expect, test } from "@playwright/test";

test("a visitor starts a free demo and sees how long it lasts", async ({ page }) => {
  await page.goto("/login");
  await page.getByTestId("start-demo").click();
  await page.locator("#demo-name").fill("Inès Martin");
  await page.locator("#demo-org").fill("Atelier Lumière");
  await page.locator("#demo-email").fill(`ines.${Date.now()}@atelier.example.com`);
  await page.locator("#demo-password").fill("Lumiere2026x");
  await page.locator("[data-testid=demo-signup] input[type=checkbox]").check();
  await page.getByRole("button", { name: "Créer mon espace de démo" }).click();
  await expect(page).not.toHaveURL(/\/login/);
  await expect(page.getByTestId("trial-banner")).toContainText(/il reste 2 j 23 h|il reste 3 j/);
});

test("the ZirconShield stamp explains who secures the browsing", async ({ page }) => {
  await page.goto("/login");
  await expect(page.getByTestId("eu-footer")).toContainText("Données hébergées en Europe");
  await page.getByTestId("zirconshield-stamp").click();
  await expect(page.getByTestId("zirconshield-panel")).toContainText("ZirconShield");
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("zirconshield-panel")).toBeHidden();
});
