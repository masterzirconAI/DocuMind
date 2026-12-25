import { expect, test } from "@playwright/test";
import { apiToken, login, uploadPdf } from "./helpers";

test("templates, due dates and protection per document type; script rule tested in the sandbox", async ({ page, request }) => {
  const token = await apiToken(request);
  const H = { Authorization: `Bearer ${token}` };
  const types = (await (await request.get("/api/v1/document-types", { headers: H })).json()) as { id: string; name: string }[];
  const t = types[0];
  try {
    await login(page);
    await page.goto("/admin/document-policies");
    await page.getByRole("button", { name: t.name, exact: false }).first().click();
    await page.getByRole("button", { name: "Enregistrer le modèle" }).click();
    await expect(page.getByTitle("Aperçu du modèle")).toBeVisible({ timeout: 15_000 });
    await page.getByRole("tab", { name: "Échéance" }).click();
    await page.getByText("Délai après l'arrivée").click();
    await page.getByRole("button", { name: "Enregistrer", exact: true }).click();
    await expect.poll(async () => Object.keys(await (await request.get("/api/v1/due-dates/rules", { headers: H })).json())).toContain(t.id);
    await page.getByRole("tab", { name: "Protection" }).click();
    await page.getByRole("button", { name: "Protéger ce type" }).click();
    await expect(page.getByText("Type protégé")).toBeVisible();

    const doc = await uploadPdf(request, token, `PROT-${Date.now().toString(36)}.pdf`, ["Document protégé"]);
    await request.patch(`/api/v1/documents/${doc.id}`, { headers: H, data: { document_type_id: t.id } });
    await expect.poll(async () => (await request.get(`/api/v1/documents/${doc.id}/download`, { headers: H })).headers()["x-document-protected"], { timeout: 20_000 }).toBe("1");
    const copy = await (await request.get(`/api/v1/documents/${doc.id}/download`, { headers: H })).body();
    await page.locator('input[type="file"][accept=".pdf,.png"]').setInputFiles({ name: "leak.pdf", mimeType: "application/pdf", buffer: copy });
    await expect(page.getByText(/Copie téléchargée/)).toBeVisible({ timeout: 15_000 });

    await page.goto("/admin/automation");
    await page.getByRole("button", { name: "Nouvelle règle" }).click();
    await page.locator("select").filter({ hasText: "Ajouter un tag" }).first().selectOption("script");
    await page.locator("textarea.font-mono").fill('if contains(title, "PROT"):\n    tags.add("e2e-script")');
    await page.getByRole("button", { name: "Tester sans rien modifier" }).click();
    await expect(page.getByText("Script valide")).toBeVisible();
  } finally {
    await request.delete(`/api/v1/protection/types/${t.id}`, { headers: H });
    await request.delete(`/api/v1/due-dates/rules/${t.id}`, { headers: H });
    await request.delete(`/api/v1/templates/${t.id}`, { headers: H });
  }
});
