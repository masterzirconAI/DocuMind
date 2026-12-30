import { expect, test } from "@playwright/test";
import { login, TENANT } from "./helpers";

test("wrong password is refused without revealing the account", async ({ page }) => {
  await page.goto("/login");
  await page.locator("#email").fill(TENANT.admin);
  await page.locator("#password").fill("not-the-password");
  await page.locator("button[type=submit]").click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page).toHaveURL(/\/login/);
});

test("sign in, land on the dashboard, sign out", async ({ page }) => {
  await login(page);
  await expect(page.getByRole("heading", { name: /(Bonjour|Bonsoir) Alice/ })).toBeVisible();
  await page.getByRole("button", { name: "Menu utilisateur" }).click();
  await page.getByRole("menuitem", { name: "Se déconnecter" }).click();
  await expect(page).toHaveURL(/\/login/);
});

test("the interface switches to English and back", async ({ page }) => {
  await login(page);
  await page.getByTestId("lang-en").click();
  await expect(page.getByRole("link", { name: "Home", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: /(Hello|Good evening) Alice/ })).toBeVisible();
  await page.getByTestId("lang-fr").click();
  await expect(page.getByRole("link", { name: "Accueil", exact: true })).toBeVisible();
});
