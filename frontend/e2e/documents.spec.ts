import { expect, test } from "@playwright/test";
import { apiToken, login, uploadPdf } from "./helpers";

test("find an uploaded document and open it in the viewer", async ({ page, request }) => {
  const token = await apiToken(request);
  const stamp = Date.now().toString(36);
  const doc = await uploadPdf(request, token, `Contrat-${stamp}.pdf`, ["Contrat de maintenance", `Reference ${stamp}`]);
  await login(page);
  await page.getByRole("link", { name: "Documents" }).first().click();
  await page.getByPlaceholder("Rechercher dans le contenu OCR, le titre, le nom de fichier ou le GUID…").fill(`Contrat-${stamp}`);
  await page.keyboard.press("Enter");
  const row = page.getByRole("link", { name: new RegExp(`Contrat-${stamp}`) }).first();
  await expect(row).toBeVisible();
  await row.click();
  await expect(page).toHaveURL(new RegExp(`/documents/${doc.id}`));
  await expect(page.getByRole("heading", { name: new RegExp(`Contrat-${stamp}`) })).toBeVisible();
  for (const tab of ["Métadonnées", "Texte", "Versions", "Signature"]) {
    await page.getByRole("tab", { name: tab, exact: true }).click();
    await expect(page.getByRole("tab", { name: tab, exact: true })).toHaveAttribute("aria-selected", "true");
  }
  await expect(page.getByText("Certification de l'organisation")).toBeVisible();
});
