import Link from "next/link";
import { Suspense } from "react";
import { Logo } from "@/components/Logo";
import { PelletLab } from "@/components/showcase/PelletLab";
import { LanguageSwitch } from "@/lib/i18n/client";

export default function AuthLayout({ children }: LayoutProps<"/">) {
  return (
    <div className="grid flex-1 lg:grid-cols-2">
      <div className="flex flex-col bg-surface">
        <header className="flex items-center justify-between px-5 py-4">
          <Link href="/">
            <Logo />
          </Link>
          <LanguageSwitch />
        </header>
        <main id="contenu" className="mx-auto my-auto w-full max-w-md px-5 py-10">
          <Suspense>{children}</Suspense>
        </main>
      </div>
      {/* Masqué sur petit écran : la 3D n'y est alors jamais chargée. */}
      <div className="hidden items-center border-l border-border-subtle p-10 lg:flex">
        <PelletLab compact />
      </div>
    </div>
  );
}
