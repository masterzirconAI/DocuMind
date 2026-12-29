import { expect, test } from "@playwright/test";
import { apiToken } from "./helpers";

/** The mobile app is played through its API: the website must wait for the phone, then open or refuse. */
const PASSWORD = "Phone-Str0ng-Pass!";
const API = "/api/v1/auth/mobile";

test("a person with the mobile app signs in only once the phone approves", async ({ page, request }) => {
  // Own account: an enrolled phone would make every other test wait.
  const email = `phone-${Date.now()}@e2e-acme.example.com`;
  const admin = { Authorization: `Bearer ${await apiToken(request)}` };
  const created = await request.post("/api/v1/users", { headers: admin, data: { email, full_name: "Paul Mobile", password: PASSWORD, role_codes: ["standard_user"] } });
  expect(created.status(), await created.text()).toBe(201);
  const enrolled = await request.post(`${API}/login`, { data: { email, password: PASSWORD, device: { name: "iPhone de Paul", platform: "ios" } } });
  expect(enrolled.status(), await enrolled.text()).toBe(200);
  const phone = { Authorization: `Bearer ${(await enrolled.json()).access_token}` };

  const start = async () => {
    await page.goto("/login");
    await page.locator("#email").fill(email);
    await page.locator("#password").fill(PASSWORD);
    await page.locator("button[type=submit]").click();
    const number = Number(await page.getByTestId("approval-number").textContent());
    const [req] = await (await request.get(`${API}/approvals`, { headers: phone })).json();
    expect(req.choices).toContain(number);
    return { number, decide: (data: object) => request.post(`${API}/approvals/${req.id}/decision`, { headers: phone, data }) };
  };

  const refused = await start();
  await refused.decide({ approve: false });
  await expect(page.getByRole("heading", { name: "Connexion refusée" })).toBeVisible();
  await page.getByRole("button", { name: "Réessayer" }).click();
  await expect(page.locator("#email")).toBeVisible();

  const accepted = await start();
  await expect(page).toHaveURL(/\/login/);
  await accepted.decide({ approve: true, number: accepted.number });
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole("heading", { name: /(Bonjour|Bonsoir) Paul/ })).toBeVisible();
});
