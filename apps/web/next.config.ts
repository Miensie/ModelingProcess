import type { NextConfig } from "next";

const csp = [
  "default-src 'self'",
  // shortcut: 'unsafe-inline' car Next écrit des scripts dans la page ; passer aux nonces si le
  // site affiche un jour du HTML saisi par un utilisateur. 'unsafe-eval' : React, en dev seulement.
  `script-src 'self' 'unsafe-inline'${process.env.NODE_ENV === "development" ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const securityHeaders = [
  { key: "Content-Security-Policy", value: csp },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  // Les liens reçus par e-mail portent un jeton dans leur adresse : jamais transmise ailleurs.
  { key: "Referrer-Policy", value: "same-origin" },
  { key: "Strict-Transport-Security", value: "max-age=31536000" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];

const nextConfig: NextConfig = {
  headers: async () => [{ source: "/:path*", headers: securityHeaders }],
  cacheComponents: true,
  partialPrefetching: true,
  // Un tour du copilote enchaîne plusieurs appels au modèle : la limite par défaut (30 s) le couperait.
  experimental: { proxyTimeout: 600_000 },
};

export default nextConfig;
