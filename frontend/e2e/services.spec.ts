import { expect, test } from "@playwright/test";
import { login } from "./helpers";

test("an administrator creates a service, joins it and works inside it", async ({ page }) => {
  const code = `SVC${Date.now().toString(36).toUpperCase()}`.slice(0, 12);
  await login(page);
  await page.goto("/admin/services");
  await page.getByRole("button", { name: "Nouveau service" }).click();
  await page.getByPlaceholder("Ressources humaines").fill(`Service ${code}`);
  await page.getByPlaceholder("RH").fill(code);
  await page.getByRole("dialog").getByRole("button", { name: "Enregistrer" }).click();
  await page.getByLabel("Filtrer les membres").fill("alice");
  await page.locator("label", { hasText: "Alice E2E" }).locator("input[type=checkbox]").check();
  await page.getByRole("button", { name: "Enregistrer" }).click();
  await expect(page.getByText("Membres enregistrés")).toBeVisible();

  await page.reload();
  await page.getByTestId("service-switcher").click();
  await page.getByRole("menuitem", { name: `Service ${code}` }).click();
  await page.goto("/documents");
  await expect(page.getByTestId("active-service-notice")).toContainText(`Service ${code}`);
});
