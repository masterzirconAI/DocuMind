import { expect, test } from "@playwright/test";
import { apiToken, login, uploadPdf } from "./helpers";

test("the processing workstation shows queues, workflow state and access rights; the mode switch opens configuration", async ({ page, request }) => {
  const token = await apiToken(request);
  const H = { Authorization: `Bearer ${token}` };
  const name = `WS-${Date.now().toString(36)}`;
  const doc = await uploadPdf(request, token, `${name}.pdf`, [`Facture ${name}`]);
  const wf = await request.post("/api/v1/workflows/definitions", { headers: H, data: {
    name: `Circuit ${name}`, kind: "state_machine",
    states: [{ key: "in", name: "Réception", initial: true }, { key: "check", name: "Contrôle", color: "#f59e0b" }, { key: "done", name: "Clos", final: true, outcome: "approved" }],
    transitions: [{ key: "go", name: "Contrôler", from: "in", to: "check" }, { key: "close", name: "Clore", from: "check", to: "done" }],
  } });
  expect(wf.ok(), await wf.text()).toBeTruthy();
  const inst = await request.post(`/api/v1/documents/${doc.id}/workflows`, { headers: H, data: { definition_id: (await wf.json()).id } });
  expect(inst.ok(), await inst.text()).toBeTruthy();
  await request.post(`/api/v1/workflows/instances/${(await inst.json()).id}/transitions/go`, { headers: H, data: {} });

  await login(page);
  await page.getByTestId("mode-work").waitFor();
  await page.goto("/workspace");
  await page.locator(`[data-queue="Circuit ${name}"]`).getByTestId("ws-queue").filter({ hasText: "Contrôle" }).click();
  await expect(page.getByTestId("ws-row")).toHaveCount(1);
  await expect(page.getByTestId("ws-row")).toContainText("Contrôle");
  await page.getByRole("tab", { name: "Droits" }).click();
  await expect(page.getByTestId("ws-access")).toContainText("Mes droits sur ce document");

  await page.getByTestId("mode-config").click();
  await expect(page).toHaveURL(/\/admin\//);
  await expect(page.getByText("Mode configuration")).toBeVisible();
});
