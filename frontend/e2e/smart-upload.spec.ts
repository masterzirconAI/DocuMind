import { expect, test } from "@playwright/test";
import { login } from "./helpers";

test("an already imported file is flagged before upload; after upload the document and its metadata are shown", async ({ page }) => {
  await login(page);
  await page.goto("/documents");
  const name = `facture-${Date.now().toString(36)}.txt`;
  const body = Buffer.from(`FACTURE\nNuméro de facture : F-${Date.now()}\nFournisseur : Atlas SARL\nMontant TTC : 1 250,00 €\nRéférence client : CL-778\n`);
  for (const round of [0, 1]) {
    await page.getByRole("button", { name: "Déposer", exact: true }).first().click();
    await page.locator("input[type=file]").setInputFiles({ name, mimeType: "text/plain", buffer: body });
    if (round === 1) {
      await expect(page.getByTestId("dup-warning")).toBeVisible();
      await page.getByTestId("dup-confirm").check();
    }
    await page.getByRole("button", { name: "Déposer (1)" }).click();
    await expect(page.getByTestId("upload-review")).toBeVisible({ timeout: 30_000 });
    await expect(page.getByTestId("discovery")).toContainText("trouvée", { timeout: 20_000 });
    await page.getByRole("button", { name: "Terminer" }).click();
  }
});
