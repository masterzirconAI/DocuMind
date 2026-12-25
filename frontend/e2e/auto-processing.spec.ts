import { expect, test } from "@playwright/test";
import { apiToken, login, uploadPdf } from "./helpers";

test("automatic processing: incoming documents wait, a member processes them from the workstation", async ({ page, request }) => {
  const token = await apiToken(request);
  const H = { Authorization: `Bearer ${token}` };
  expect((await request.put("/api/v1/auto-processing/config", { headers: H, data: { enabled: true, hold_incoming: true } })).ok()).toBeTruthy();
  await request.put("/api/v1/auto-processing/me", { headers: H, data: { enabled: false } });
  try {
    const name = `AUTO-${Date.now().toString(36)}`;
    const doc = await uploadPdf(request, token, `${name}.pdf`, [`Facture ${name}`]);
    await expect.poll(async () => ((await (await request.get("/api/v1/auto-processing/pending", { headers: H })).json()).items as { id: string }[])
      .some((d) => d.id === doc.id), { timeout: 30_000 }).toBe(true);

    await login(page);
    await page.goto("/workspace");
    await page.getByTestId("ws-basket").filter({ hasText: "En attente de traitement" }).click();
    await page.getByTestId("ws-row").filter({ hasText: name }).click();
    await page.getByTestId("auto-process-one").click();
    await expect.poll(async () => (await (await request.get(`/api/v1/documents/${doc.id}`, { headers: H })).json()).status, { timeout: 30_000 })
      .not.toBe("uploaded");
    await expect(page.getByTestId("ws-row").filter({ hasText: name })).toHaveCount(0, { timeout: 15_000 });
  } finally {
    await request.put("/api/v1/auto-processing/config", { headers: H, data: { enabled: false } });
  }
});
