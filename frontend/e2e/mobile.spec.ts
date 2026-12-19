import { expect, test } from "@playwright/test";
import { login } from "./helpers";

test("mobile: navigation drawer and no horizontal overflow", async ({ page }) => {
  await login(page);
  for (const path of ["/", "/documents", "/signatures", "/settings"]) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow, `horizontal overflow on ${path}`).toBeLessThanOrEqual(1);
  }
  await page.getByTestId("mobile-menu").click();
  const nav = page.getByTestId("mobile-nav");
  await expect(nav).toBeVisible();
  await nav.getByRole("link", { name: "Documents" }).click();
  await expect(page).toHaveURL(/\/documents$/);
  await expect(nav).toBeHidden();
});
