import { bindings, defineConfig, defineWorker } from "cf/config";

export default defineConfig({
  worker: defineWorker({
    name: "matprocess",
    entrypoint: "vinext/server/fetch-handler",
    compatibilityDate: "2026-12-27",
    assets: {
      htmlHandling: "none",
      notFoundHandling: "none",
      runWorkerFirst: ["/*", "!/_next/static/*", "!/*/_next/static/*"],
    },
    env: {
      ASSETS: bindings.assets(),
      // Lus par src/proxy.ts. Valeurs saisies à la main : docs/deploiement.md
      API_URL: bindings.secret(),
      PROXY_SECRET: bindings.secret(),
    },
  }),
});
