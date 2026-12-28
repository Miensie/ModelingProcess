import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  {
    // GSAP lance une minuterie à l'import : le rendu serveur échoue alors sur Cloudflare (erreur 500).
    rules: {
      "no-restricted-imports": ["error", { patterns: [{ regex: "^gsap", message: "Passer par src/lib/gsap.ts." }] }],
    },
  },
  // Override default ignores of eslint-config-next.
  globalIgnores([
    // Default ignores of eslint-config-next:
    ".next/**",
    "out/**",
    "build/**",
    "next-env.d.ts",
    "dist/**",
    ".vinext/**",
    ".cloudflare/**",
  ]),
]);

export default eslintConfig;
