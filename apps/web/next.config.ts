import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  // Un tour du copilote enchaîne plusieurs appels au modèle : la limite par défaut (30 s) le couperait.
  experimental: { proxyTimeout: 600_000 },
};

export default nextConfig;
