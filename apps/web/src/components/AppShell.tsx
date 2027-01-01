"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useRef, useState, type ReactNode } from "react";
import { CopilotPanel } from "@/components/CopilotPanel";
import { Logo } from "@/components/Logo";
import { api, useResource } from "@/lib/client";
import { useMotion } from "@/lib/gsap";
import { LanguageSwitch, useT } from "@/lib/i18n/client";
import { msg } from "@/lib/i18n/core";
import type { Me } from "@/lib/types";

const NAV = [
  { href: "/projets", label: msg("Projets"), icon: "M3 6h6l2 2h10v11H3z" },
  { href: "/bibliotheque", label: msg("Bibliothèque de modèles"), icon: "M5 4h4v16H5zM9 4h4v16H9zM14 5l4-1 3 15-4 1z" },
  { href: "/materiaux", label: msg("Matériaux"), icon: "M12 3l8 4.5v9L12 21l-8-4.5v-9zM4 7.5l8 4.5 8-4.5M12 12v9" },
  { href: "/equipe", label: msg("Équipe"), icon: "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2.5 20a6.5 6.5 0 0 1 13 0M16 4.5a3.5 3.5 0 0 1 0 6.5M18 14.5a6.5 6.5 0 0 1 3.5 5.5" },
  { href: "/guide", label: msg("Guide"), icon: "M12 6c-2-1.5-5-2-9-2v14c4 0 7 .5 9 2 2-1.5 5-2 9-2V4c-4 0-7 .5-9 2zM12 6v14" },
];

export function AppShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const { t } = useT();
  const [copilot, setCopilot] = useState(false);
  const { data: me } = useResource<Me>("/me");
  const org = me?.memberships.find(
    (m) => m.organization_id === me.active_organization_id,
  );
  // Repère de changement de page : un court glissement, sans masquer le contenu.
  const main = useRef<HTMLElement>(null);
  const shown = useRef<string>(null);
  useMotion(
    ({ gsap }) => {
      if (shown.current && shown.current !== pathname)
        gsap.from(main.current, { y: 10, duration: 0.25, ease: "power2.out", clearProps: "transform" });
      shown.current = pathname;
    },
    [pathname],
  );
  return (
    <>
      <header className="sticky top-0 z-10 flex h-14 items-center justify-between gap-2 border-b border-border-subtle bg-surface px-4">
        <div className="flex min-w-0 items-center gap-3">
          <Link href="/projets">
            <Logo compact />
          </Link>
          {org && (
            <span className="hidden truncate border-l border-border-subtle pl-3 text-sm text-text-muted sm:inline">
              {org.organization_name}
            </span>
          )}
        </div>
        <div className="flex items-center gap-1 text-sm sm:gap-3">
          {me && <span className="hidden sm:inline">{me.name}</span>}
          <button
            type="button"
            aria-expanded={copilot}
            className="min-h-9 rounded-md border border-border-input px-2 sm:px-3"
            onClick={() => setCopilot(!copilot)}
          >
            {t("Copilote")}
          </button>
          <LanguageSwitch />
          <button
            type="button"
            className="min-h-9 rounded-md px-2 whitespace-nowrap text-text-muted hover:bg-bg hover:text-text sm:px-3"
            onClick={async () => {
              await api("/auth/logout", { method: "POST" }).catch(
                () => undefined,
              );
              router.push("/connexion");
            }}
          >
            {t("Se déconnecter")}
          </button>
        </div>
      </header>
      <div className="flex flex-1 flex-col md:flex-row">
        <nav
          aria-label={t("Principale")}
          className="border-b border-border-subtle bg-surface p-2 md:w-60 md:shrink-0 md:border-r md:border-b-0 md:p-3"
        >
          <ul className="flex flex-wrap gap-1 md:sticky md:top-17 md:flex-col">
            {NAV.map((item) => {
              // Études et runs font partie des projets.
              const current =
                pathname.startsWith(item.href) ||
                (item.href === "/projets" && /^\/(etudes|runs|comparaison)/.test(pathname));
              return (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    aria-current={pathname === item.href ? "page" : current ? "true" : undefined}
                    className={`flex min-h-9 items-center gap-2.5 rounded-md px-3 py-2 transition-colors duration-150 ${current ? "bg-bg font-semibold text-primary" : "text-text-muted hover:bg-bg hover:text-text"}`}
                  >
                    <svg
                      viewBox="0 0 24 24"
                      aria-hidden="true"
                      className="hidden size-4.5 shrink-0 sm:block"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="1.6"
                      strokeLinejoin="round"
                      strokeLinecap="round"
                    >
                      <path d={item.icon} />
                    </svg>
                    {t(item.label)}
                  </Link>
                </li>
              );
            })}
          </ul>
        </nav>
        <main ref={main} id="contenu" className="min-w-0 flex-1 p-4 md:p-8">
          {children}
        </main>
        {copilot && <CopilotPanel onClose={() => setCopilot(false)} />}
      </div>
    </>
  );
}
