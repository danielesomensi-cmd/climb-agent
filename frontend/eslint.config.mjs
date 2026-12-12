import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  // Override default ignores of eslint-config-next.
  globalIgnores([
    // Default ignores of eslint-config-next:
    ".next/**",
    "out/**",
    "build/**",
    "next-env.d.ts",
    // D289-fix: legacy files outside src/, kept as they are (the DEMO
    // prototypes and the CommonJS service-worker build script). `npm run lint`
    // lints the whole folder and was red on them alone.
    "DEMO/**",
    "demo.jsx",
    "ios-frame.jsx",
    "scripts/build-sw.js",
  ]),
]);

export default eslintConfig;
