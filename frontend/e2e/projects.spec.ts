import { expect, test } from "@playwright/test";
import { login } from "./helpers";

test("create a Kanban project, add an item and move it across the board", async ({ page }) => {
  const code = `K${Date.now().toString(36).toUpperCase()}`.slice(0, 10);
  await login(page);
  await page.goto("/projects");
  await page.getByRole("button", { name: "Nouveau projet" }).first().click();
  await page.getByPlaceholder("Refonte du portail client").fill(`Projet ${code}`);
  await page.getByPlaceholder("CRM").fill(code);
  await page.getByRole("dialog").locator("select").first().selectOption("kanban");
  await page.getByRole("button", { name: "Créer" }).click();
  await expect(page.getByRole("heading", { name: `Projet ${code}` })).toBeVisible();

  await page.getByRole("button", { name: "Nouvel élément" }).click();
  await page.getByRole("dialog").locator("input").first().fill("Préparer la recette");
  await page.getByRole("dialog").getByRole("button", { name: "Enregistrer" }).click();
  await expect(page.getByText("Élément créé")).toBeVisible();

  await page.getByRole("tab", { name: "Tableau" }).click();
  const card = page.getByTestId(`task-${code}-1`);
  await expect(page.getByTestId("column-backlog")).toContainText("Préparer la recette");
  await card.dragTo(page.getByTestId("column-in_progress"));
  await expect(page.getByTestId("column-in_progress")).toContainText("Préparer la recette");

  await page.getByRole("tab", { name: "Vue d'ensemble" }).click();
  await expect(page.getByText("Éléments ouverts")).toBeVisible();
});
