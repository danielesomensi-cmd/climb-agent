/**
 * D289-fix (F9) — repo hygiene the review found.
 *
 * - `npm run lint` (eslint on the whole folder) was red on origin/main only
 *   because of legacy files outside src/: the DEMO prototypes and the
 *   CommonJS service-worker build script. They are ignored, not deleted.
 * - `.gitignore` had an unanchored `reports/` (meant for the reports of
 *   scripts/admin_dashboard.py --md, written at the repo root): it also hid
 *   frontend/src/app/(main)/reports, so a new file there was silently left
 *   out of a commit. Anchored to the root.
 */
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { ESLint } from "eslint";

describe("eslint ignores the legacy files, not the app", () => {
  const eslint = new ESLint({ cwd: process.cwd() });

  it.each(["DEMO/demo.jsx", "DEMO/ios-frame.jsx", "demo.jsx", "ios-frame.jsx", "scripts/build-sw.js"])(
    "%s is ignored",
    async (file) => {
      expect(await eslint.isPathIgnored(file)).toBe(true);
    },
  );

  it("src/ is still linted", async () => {
    expect(await eslint.isPathIgnored("src/lib/day-layout.ts")).toBe(false);
    expect(await eslint.isPathIgnored("src/app/(main)/reports/weekly/page.tsx")).toBe(false);
  });
});

describe(".gitignore", () => {
  const lines = readFileSync(join(process.cwd(), "..", ".gitignore"), "utf8")
    .split("\n")
    .map((l) => l.trim())
    .filter((l) => l && !l.startsWith("#"));

  it("ignores the admin reports at the root only", () => {
    expect(lines).toContain("/reports/");
    expect(lines).not.toContain("reports/");
    expect(lines).not.toContain("reports");
  });
});
