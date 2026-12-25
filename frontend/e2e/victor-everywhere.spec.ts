import { expect, test } from "@playwright/test";
import { login } from "./helpers";

test("Victor can be launched from any module with the page or the selection as context", async ({ page }) => {
  await login(page);
  await page.goto("/documents");
  await page.getByTestId("launch-victor").first().click();
  await expect(page.getByTestId("victor-dock")).toBeVisible();
  await expect(page.getByTestId("victor-context")).toContainText("Documents");
  await page.getByRole("button", { name: "Fermer", exact: true }).first().click();
  await page.goto("/victor?tab=delegations");
  await page.getByTestId("delegation-new").click();
  const name = `Délégation ${Date.now().toString(36)}`;
  await page.getByPlaceholder("Factures reçues").fill(name);
  await page.getByPlaceholder("Résume le document").fill("Résume chaque document reçu et ajoute le tag à-revoir");
  await page.getByTestId("delegation-save").click();
  await expect(page.getByText(name).first()).toBeVisible();
  await page.goto("/victor?tab=history");
  await expect(page.getByText("Historique des traitements").first()).toBeVisible();
});
