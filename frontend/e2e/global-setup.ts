import { request, type FullConfig } from "@playwright/test";
import { TENANT } from "./helpers";

/** Creates the e2e organisation once, through the platform API (bootstrap super admin from the environment). */
export default async function globalSetup(config: FullConfig) {
  const baseURL = config.projects[0].use.baseURL as string;
  const email = process.env.E2E_PLATFORM_EMAIL ?? process.env.DOCUMIND_BOOTSTRAP_ADMIN_EMAIL;
  const password = process.env.E2E_PLATFORM_PASSWORD ?? process.env.DOCUMIND_BOOTSTRAP_ADMIN_PASSWORD;
  if (!email || !password) throw new Error("Set E2E_PLATFORM_EMAIL / E2E_PLATFORM_PASSWORD (bootstrap super admin)");
  const ctx = await request.newContext({ baseURL });
  const login = await ctx.post("/api/v1/auth/login", { data: { email, password } });
  if (!login.ok()) throw new Error(`Platform login failed: ${login.status()} ${await login.text()}`);
  const token = (await login.json()).access_token;
  const r = await ctx.post("/api/v1/platform/tenants", {
    headers: { Authorization: `Bearer ${token}` },
    data: { name: "E2E Acme", slug: TENANT.slug, plan_code: "business", admin_email: TENANT.admin,
            admin_full_name: "Alice E2E", admin_password: TENANT.password },
  });
  if (!r.ok() && r.status() !== 409) throw new Error(`Tenant creation failed: ${r.status()} ${await r.text()}`);
  // The project module is sold separately: switch it on for the test organisation.
  const list = await (await ctx.get("/api/v1/platform/tenants", { headers: { Authorization: `Bearer ${token}` } })).json();
  const tenant = (Array.isArray(list) ? list : list.items).find((t: { slug: string }) => t.slug === TENANT.slug);
  await ctx.put(`/api/v1/platform/tenants/${tenant.id}/modules`, { headers: { Authorization: `Bearer ${token}` }, data: { modules: { projects: true } } });
  await ctx.dispose();
}
