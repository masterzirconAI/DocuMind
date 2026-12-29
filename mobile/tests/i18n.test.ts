import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";
import { en } from "../src/en";

const files = (dir: string): string[] => readdirSync(dir, { withFileTypes: true }).flatMap((f) =>
  f.isDirectory() ? files(join(dir, f.name)) : /\.tsx?$/.test(f.name) ? [join(dir, f.name)] : []);

it("every text shown has an English version with the same placeholders", () => {
  const root = join(import.meta.dirname, "..");
  const keys = new Set([...files(join(root, "app")), ...files(join(root, "src"))]
    .flatMap((f) => [...readFileSync(f, "utf8").matchAll(/\bt\("((?:[^"\\]|\\.)*)"/g)].map((m) => m[1])));
  expect(keys.size).toBeGreaterThan(100);
  const slots = (s: string) => [...s.matchAll(/\{\w+\}/g)].map((m) => m[0]).sort();
  for (const k of keys) {
    expect(en, k).toHaveProperty([k]);
    expect(slots(en[k]), k).toEqual(slots(k));
  }
});
