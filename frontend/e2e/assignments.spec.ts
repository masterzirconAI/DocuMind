import { expect, test } from "@playwright/test";
import { apiToken, login, uploadPdf } from "./helpers";

test("assign a document for information to myself, answer it, and see business and technical history", async ({ page, request }) => {
  const token = await apiToken(request);
  const H = { Authorization: `Bearer ${token}` };
  const name = `ASSIGN-${Date.now().toString(36)}`;
  const doc = await uploadPdf(request, token, `${name}.pdf`, [`Contrat ${name}`]);
  const me = await (await request.get("/api/v1/auth/me", { headers: H })).json();
  const uid = (me.user ?? me).id as string;

  await login(page);
  await page.goto(`/documents/${doc.id}`);
  await page.getByTestId("viewer-assign").click();
  await page.getByText("Pour information").click();
  await page.getByTestId("assign-user").selectOption(uid);
  await page.getByTestId("assign-send").click();
  await expect(page.getByTestId("assignment-cards")).toBeVisible();
  await page.getByRole("button", { name: "J'ai pris connaissance" }).click();
  await expect(page.getByTestId("assignment-cards")).toContainText("Pris en compte");

  await page.getByRole("tab", { name: "Historique" }).click().catch(() => page.getByText("Historique").first().click());
  await expect(page.getByTestId("entity-history")).toContainText("Document importé");
  await page.getByTestId("history-technical").click();
  await expect(page.getByTestId("entity-history")).toContainText("text_extraction");
});
