import Link from "next/link";
import { Suspense } from "react";

import { Logo } from "@/components/Logo";
import { PelletLab } from "@/components/showcase/PelletLab";
import { RevealList } from "@/components/showcase/Reveal";
import { BracketStory, MouldStory } from "@/components/showcase/Stories";
import { getHealth } from "@/lib/api";
import { LanguageSwitch } from "@/lib/i18n/client";
import { getT } from "@/lib/i18n/server";

async function ApiStatus() {
  const health = await getHealth();
  const t = await getT();
  return health ? (
    <p className="text-success">
      <span aria-hidden="true">✓ </span>
      {t("Service opérationnel")}
    </p>
  ) : (
    <p className="text-warning">
      <span aria-hidden="true">◷ </span>
      {t("Le service se réveille : il répondra dans une minute environ.")}
    </p>
  );
}

const primary =
  "inline-flex min-h-11 items-center rounded-md bg-primary-bg px-5 font-medium text-on-primary hover:brightness-110";
const secondary =
  "inline-flex min-h-11 items-center rounded-md border border-border-input px-5 font-medium hover:bg-surface";

export default async function Home() {
  const t = await getT();
  const kept = [
    [t("La source de chaque valeur"), t("Mesure, fiche technique ou hypothèse : une valeur d'exemple est signalée jusqu'à ce que vous la remplaciez.")],
    [t("Chaque version de l'étude"), t("Modifier un paramètre crée une version. Les anciens résultats restent consultables et comparables.")],
    [t("Les limites du modèle"), t("Le statut de confiance dit ce qui a été vérifié, et ce qui ne l'a pas été.")],
    [t("Un dossier à transmettre"), t("Hypothèses, équations, sources, maillage et résultats réunis dans un PDF.")],
  ];
  return (
    <>
      <header className="mx-auto flex w-full max-w-7xl flex-wrap items-center justify-between gap-3 px-5 py-4">
        <Logo />
        <nav aria-label={t("Principale")} className="flex items-center gap-2 text-sm">
          <Link href="/guide" className="inline-flex min-h-9 items-center px-2 hover:underline">
            {t("Guide")}
          </Link>
          <Link href="/connexion" className="inline-flex min-h-9 items-center px-2 hover:underline">
            {t("Se connecter")}
          </Link>
          <LanguageSwitch />
        </nav>
      </header>
      <main id="contenu" className="flex-1">
        <div className="mx-auto grid max-w-7xl items-center gap-10 px-5 pt-6 pb-16 lg:min-h-[calc(100svh-4.5rem)] lg:grid-cols-12">
          <div className="flex flex-col gap-6 lg:col-span-6">
            <h1 className="text-4xl leading-[1.05] font-semibold text-balance sm:text-6xl">
              {t("Voyez ce qui se passe dans la matière.")}
            </h1>
            <p className="max-w-xl text-lg text-text-muted">
              {t("Matprocess calcule la chaleur, la diffusion, les réactions et les contraintes thermiques dans vos matériaux, de la courbe à la pièce en 3D.")}
            </p>
            <p className="flex flex-wrap gap-3">
              <Link href="/inscription" className={primary}>
                {t("Créer un compte")}
              </Link>
              <Link href="/guide" className={secondary}>
                {t("Faire un premier calcul")}
              </Link>
            </p>
          </div>
          <div className="lg:col-span-6">
            <PelletLab />
          </div>
        </div>
        <MouldStory />
        <BracketStory />
        <section className="border-t border-border-subtle">
          <div className="mx-auto grid max-w-7xl gap-10 px-5 py-24 lg:grid-cols-12">
            <h2 className="text-2xl leading-tight font-semibold text-balance sm:text-4xl lg:col-span-5">
              {t("Un résultat ne vaut que ce qu'on sait de lui.")}
            </h2>
            <RevealList className="lg:col-span-7">
              {kept.map(([term, text]) => (
                <div
                  key={term}
                  className="grid gap-1 border-t border-border-subtle py-5 first:border-t-0 first:pt-0 sm:grid-cols-[14rem_1fr] sm:gap-6"
                >
                  <dt className="text-base font-semibold">{term}</dt>
                  <dd className="max-w-prose text-base text-text-muted">{text}</dd>
                </div>
              ))}
            </RevealList>
          </div>
        </section>
        <section className="border-t border-border-subtle bg-surface">
          <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-6 px-5 py-16">
            <h2 className="max-w-xl text-2xl leading-tight font-semibold text-balance sm:text-3xl">
              {t("Commencez par le granulé, puis mettez vos propres valeurs.")}
            </h2>
            <Link href="/inscription" className={primary}>
              {t("Créer un compte")}
            </Link>
          </div>
        </section>
      </main>
      <footer className="border-t border-border-subtle">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-5 py-6 text-sm">
          <p className="text-text-muted">
            {t("Version d'essai. Les résultats ne remplacent ni un essai, ni l'avis d'un spécialiste.")}
          </p>
          <div role="status">
            <Suspense fallback={<p className="text-text-muted">{t("Vérification du service…")}</p>}>
              <ApiStatus />
            </Suspense>
          </div>
        </div>
      </footer>
    </>
  );
}
