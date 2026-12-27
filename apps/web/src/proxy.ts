import { type NextRequest, NextResponse } from "next/server";

export const config = { matcher: "/api/:path*" };

// Le navigateur appelle /api sur la même origine : le cookie de session (HttpOnly, SameSite=Lax)
// circule sans CORS, et l'adresse de l'API reste côté serveur.
export function proxy(request: NextRequest) {
  const headers = new Headers(request.headers);
  headers.delete("x-client-ip");
  headers.delete("x-proxy-secret");
  // Sur Cloudflare : adresse du visiteur, que l'API croit seulement avec le secret partagé.
  const ip = headers.get("cf-connecting-ip");
  const secret = process.env.PROXY_SECRET;
  if (ip && secret) {
    headers.set("x-client-ip", ip);
    headers.set("x-proxy-secret", secret);
  }
  const { pathname, search } = request.nextUrl;
  const target = new URL(pathname + search, process.env.API_URL ?? "http://127.0.0.1:8000");
  return NextResponse.rewrite(target, { request: { headers } });
}
