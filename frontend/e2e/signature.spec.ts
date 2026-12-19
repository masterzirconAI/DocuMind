import { expect, test } from "@playwright/test";
import { apiToken, login, uploadPdf } from "./helpers";

test("request a signature from an external person who signs on the public page", async ({ page, browser, request }) => {
  const token = await apiToken(request);
  const doc = await uploadPdf(request, token, `Devis-${Date.now()}.pdf`, ["Devis 2027", "Montant 12 000 EUR"]);
  await login(page);
  await page.goto(`/documents/${doc.id}?tab=signatures`);
  await page.getByRole("button", { name: "Demander une signature" }).first().click();
  await page.getByLabel("Nom du signataire externe").fill("Jean Client");
  await page.getByLabel("E-mail du signataire externe").fill("jean.client@example.com");
  await page.getByRole("button", { name: "Externe" }).click();
  await page.getByRole("button", { name: "Envoyer" }).click();
  // No SMTP in CI: the personal link is shown to the sender.
  const link = await page.locator("input[readonly]").first().inputValue();
  expect(link).toContain("/sign/");
  await page.getByRole("button", { name: "Terminé" }).click();

  const signer = await (await browser.newContext({ locale: "fr-FR" })).newPage();
  await signer.goto(new URL(link).pathname);
  await expect(signer.getByText("Jean Client").first()).toBeVisible();
  const pad = signer.getByLabel("Zone de signature");
  const box = (await pad.boundingBox())!;
  await signer.mouse.move(box.x + 20, box.y + box.height / 2);
  await signer.mouse.down();
  for (let i = 1; i < 20; i++) await signer.mouse.move(box.x + 20 + i * 12, box.y + box.height / 2 + (i % 2 ? -15 : 15));
  await signer.mouse.up();
  await signer.locator("input[type=checkbox]").check();
  await signer.getByRole("button", { name: "Signer le document" }).click();
  await expect(signer.getByText("Merci, votre signature est enregistrée")).toBeVisible();

  await page.reload();
  await expect(page.getByText(/Version signée : v2/)).toBeVisible();
});
