import { expect, type APIRequestContext, type Page } from "@playwright/test";

export const TENANT = { slug: "e2e-acme", admin: "admin@e2e-acme.example.com", password: "E2e-Str0ng-Pass!" };

export async function login(page: Page, email = TENANT.admin, password = TENANT.password) {
  await page.goto("/login");
  await page.locator("#email").fill(email);
  await page.locator("#password").fill(password);
  await page.locator("button[type=submit]").click();
  await expect(page).toHaveURL(/\/$/);
}

export async function apiToken(request: APIRequestContext, email = TENANT.admin, password = TENANT.password) {
  const r = await request.post("/api/v1/auth/login", { data: { email, password } });
  expect(r.ok(), await r.text()).toBeTruthy();
  return (await r.json()).access_token as string;
}

/** A small valid one-page PDF with real text (extractable without OCR). */
export function textPdf(lines: string[]): Buffer {
  const content = ["BT", "/F1 14 Tf", "72 760 Td", ...lines.flatMap((l, i) => [i ? "0 -22 Td" : "", `(${l.replace(/[()\\]/g, "")}) Tj`]), "ET"].filter(Boolean).join("\n");
  const objs = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
    `<< /Length ${content.length} >>\nstream\n${content}\nendstream`,
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
  ];
  let out = "%PDF-1.4\n";
  const offsets: number[] = [];
  objs.forEach((o, i) => { offsets.push(out.length); out += `${i + 1} 0 obj\n${o}\nendobj\n`; });
  const xref = out.length;
  out += `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n${offsets.map((o) => `${String(o).padStart(10, "0")} 00000 n \n`).join("")}`;
  out += `trailer\n<< /Size ${objs.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  return Buffer.from(out, "latin1");
}

export async function uploadPdf(request: APIRequestContext, token: string, name: string, lines: string[]) {
  const r = await request.post("/api/v1/documents", {
    headers: { Authorization: `Bearer ${token}` },
    multipart: { file: { name, mimeType: "application/pdf", buffer: textPdf(lines) } },
  });
  expect(r.status(), await r.text()).toBe(201);
  return (await r.json()) as { id: string; title: string };
}
