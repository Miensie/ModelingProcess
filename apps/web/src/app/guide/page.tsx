import Link from "next/link";
import { Logo } from "@/components/Logo";
import { LanguageSwitch } from "@/lib/i18n/client";
import { translate, type Locale } from "@/lib/i18n/core";
import { getLocale } from "@/lib/i18n/server";

type Section = { title: string; intro?: string; steps?: string[]; points?: string[] };

// [[libellé]] : texte d'un bouton ou d'un champ, repris du catalogue pour rester identique à
// l'écran dans les deux langues.
const GUIDE: Record<Locale, { title: string; intro: string; sections: Section[] }> = {
  fr: {
    title: "Guide de démarrage",
    intro:
      "Matprocess calcule des problèmes de chaleur, de diffusion, de cinétique et de contraintes thermiques. Ce guide mène à un premier résultat, puis explique comment le lire.",
    sections: [
      {
        title: "1. Créer son compte",
        steps: [
          "Choisissez [[Créer un compte]] et indiquez le nom de votre organisation.",
          "Ouvrez le lien reçu par e-mail et saisissez le mot de passe choisi à l'inscription.",
          "Connectez-vous : la page [[Projets]] s'ouvre.",
        ],
      },
      {
        title: "2. Premier calcul : refroidir un granulé de polyéthylène",
        intro:
          "Un granulé chaud tombe dans l'eau. On cherche le temps pour que son cœur passe sous une température donnée.",
        steps: [
          "Créez un projet, puis ouvrez-le.",
          "Sous [[Nouvelle étude avancée]], donnez un intitulé, choisissez [[Refroidissement d'un granulé de PE dans l'eau (D1)]] et cliquez sur [[Créer depuis le point de départ]].",
          "Dans [[Arbre du modèle]], ouvrez [[Seuil]] et saisissez 80 °C.",
          "Cliquez sur [[Enregistrer la version {n}]], puis sur [[Lancer le calcul]].",
          "Le temps calculé doit valoir environ 4,415 s : c'est aussi la solution exacte de ce problème.",
        ],
      },
      {
        title: "3. Mettre ses propres valeurs",
        points: [
          "Les valeurs de départ sont des exemples. Remplacez-les par les vôtres et indiquez leur source : mesure, fiche technique ou hypothèse.",
          "Chaque enregistrement crée une version. Les anciennes versions et leurs résultats restent consultables.",
          "Les unités sont vérifiées : une valeur donnée dans une unité incompatible est refusée avec une explication.",
        ],
      },
      {
        title: "4. Lire un résultat",
        points: [
          "« Exploratoire » : au moins une valeur est illustrative ou non confirmée. Le résultat ne doit pas servir à décider.",
          "« Valeurs sourcées, résolution non vérifiée » : les valeurs ont une source, mais personne n'a contrôlé la précision du calcul ni comparé le résultat à une mesure.",
          "Lisez les avertissements et les limites du modèle avant de conclure.",
          "[[Télécharger le dossier de simulation (PDF)]] donne les hypothèses, les équations, les sources et les résultats. Les séries se téléchargent aussi en CSV.",
        ],
      },
      {
        title: "5. Pièces en 2D et en 3D",
        intro:
          "Deux points de départ utilisent les éléments finis : [[Refroidissement d'une pièce dans son moule (D5)]] et [[Contraintes thermiques dans une patte en aluminium (D6)]].",
        points: [
          "La géométrie, le maillage, les matériaux et les conditions se modifient dans l'arbre du modèle.",
          "Un maillage plus fin est plus précis, mais plus long. Commencez par le maillage proposé.",
        ],
      },
      {
        title: "6. Le copilote",
        points: [
          "[[Copilote]] construit une étude à partir de votre description et explique les résultats. Il peut être désactivé pendant les essais.",
          "Il ne lance rien seul : vous cliquez sur [[Confirmer et lancer]] après avoir vérifié les valeurs.",
          "Il signale les nombres dont il ne connaît pas l'origine. Vérifiez-les.",
          "Vos messages sont transmis à un fournisseur d'intelligence artificielle : n'y mettez rien de confidentiel.",
        ],
      },
      {
        title: "7. Travailler à plusieurs",
        points: [
          "La page [[Équipe]] sert à inviter des collègues, à choisir leur rôle et à changer d'organisation.",
          "La personne invitée doit avoir un compte avec l'adresse qui a reçu l'invitation. Le lien est valable 7 jours.",
          "Les projets sont visibles par tous les membres de l'organisation, et par eux seuls.",
        ],
      },
      {
        title: "8. Limites de la version d'essai",
        points: [
          "Après un moment sans visite, le service s'endort : la première page peut demander plus d'une minute.",
          "Un calcul simple prend une vingtaine de secondes. Une grande étude 3D peut dépasser les capacités actuelles et échouer.",
          "Les données ne sont pas encore sauvegardées régulièrement : gardez une copie de vos dossiers PDF et de vos CSV.",
          "Chaque calcul utilise des crédits, 1 crédit pour 1 heure de processeur. Un calcul en échec n'est pas décompté ; un calcul arrêté pour dépassement de délai l'est.",
          "Les résultats aident à comprendre et à comparer. Ils ne remplacent ni un essai, ni l'avis d'un spécialiste, surtout pour la sécurité.",
        ],
      },
    ],
  },
  en: {
    title: "Getting started",
    intro:
      "Matprocess solves heat, diffusion, kinetics and thermal stress problems. This guide takes you to a first result, then explains how to read it.",
    sections: [
      {
        title: "1. Create your account",
        steps: [
          "Choose [[Créer un compte]] and enter the name of your organisation.",
          "Open the link you receive by email and enter the password you chose when signing up.",
          "Sign in: the [[Projets]] page opens.",
        ],
      },
      {
        title: "2. First run: cooling a polyethylene pellet",
        intro:
          "A hot pellet drops into water. We want the time for its core to fall below a given temperature.",
        steps: [
          "Create a project, then open it.",
          "Under [[Nouvelle étude avancée]], enter a title, choose [[Refroidissement d'un granulé de PE dans l'eau (D1)]] and click [[Créer depuis le point de départ]].",
          "In [[Arbre du modèle]], open [[Seuil]] and enter 80 °C.",
          "Click [[Enregistrer la version {n}]], then [[Lancer le calcul]].",
          "The computed time should be about 4.415 s, which is also the exact solution of this problem.",
        ],
      },
      {
        title: "3. Use your own values",
        points: [
          "The starting values are examples. Replace them with yours and state their source: measurement, data sheet or assumption.",
          "Each save creates a version. Earlier versions and their results remain available.",
          "Units are checked: a value given in an incompatible unit is refused with an explanation.",
        ],
      },
      {
        title: "4. Read a result",
        points: [
          "“Exploratory”: at least one value is illustrative or not confirmed. Do not base a decision on the result.",
          "“Sourced values, solution not verified”: the values have a source, but nobody has checked the accuracy of the calculation or compared the result with a measurement.",
          "Read the warnings and the limits of the model before drawing conclusions.",
          "[[Télécharger le dossier de simulation (PDF)]] gives the assumptions, equations, sources and results. The series can also be downloaded as CSV.",
        ],
      },
      {
        title: "5. 2D and 3D parts",
        intro:
          "Two starting points use finite elements: [[Refroidissement d'une pièce dans son moule (D5)]] and [[Contraintes thermiques dans une patte en aluminium (D6)]].",
        points: [
          "Geometry, mesh, materials and conditions are edited in the model tree.",
          "A finer mesh is more accurate but slower. Start with the mesh provided.",
        ],
      },
      {
        title: "6. The copilot",
        points: [
          "[[Copilote]] builds a study from your description and explains the results. It may be switched off during the trial.",
          "It never starts a run by itself: you click [[Confirmer et lancer]] after checking the values.",
          "It flags numbers whose origin it does not know. Check them.",
          "Your messages are sent to an artificial intelligence provider: do not include anything confidential.",
        ],
      },
      {
        title: "7. Work as a team",
        points: [
          "Use the [[Équipe]] page to invite colleagues, choose their role and switch organisation.",
          "The invited person needs an account with the address that received the invitation. The link is valid for 7 days.",
          "Projects are visible to all members of the organisation, and only to them.",
        ],
      },
      {
        title: "8. Limits of the trial version",
        points: [
          "After a while without visits the service goes to sleep: the first page can take more than a minute.",
          "A simple run takes about twenty seconds. A large 3D study may exceed the current capacity and fail.",
          "Data is not backed up regularly yet: keep a copy of your PDF reports and CSV files.",
          "Each run uses credits, 1 credit for 1 processor hour. A failed run is not charged; a run stopped for exceeding its time limit is.",
          "Results help you understand and compare. They do not replace a test or a specialist's opinion, especially where safety is involved.",
        ],
      },
    ],
  },
};

export default async function GuidePage() {
  const locale = await getLocale();
  const { title, intro, sections } = GUIDE[locale];
  const text = (s: string) =>
    s.split(/\[\[(.+?)\]\]/).map((part, i) =>
      i % 2 ? <strong key={i}>{translate(locale, part, { n: 2 })}</strong> : part,
    );
  return (
    <>
      <header className="flex items-center justify-between border-b border-border-subtle bg-surface px-4 py-3">
        <Link href="/">
          <Logo />
        </Link>
        <LanguageSwitch />
      </header>
      <main id="contenu" className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-10 px-5 py-12 text-base">
        <div>
          <h1 className="mb-3 text-3xl font-semibold">{title}</h1>
          <p>{intro}</p>
        </div>
        {sections.map((s) => (
          <section key={s.title} className="flex flex-col gap-3 border-t border-border-subtle pt-8">
            <h2 className="text-xl font-semibold">{s.title}</h2>
            {s.intro && <p>{text(s.intro)}</p>}
            {s.steps && (
              <ol className="list-decimal space-y-1 pl-6">
                {s.steps.map((x) => (
                  <li key={x}>{text(x)}</li>
                ))}
              </ol>
            )}
            {s.points && (
              <ul className="list-disc space-y-1 pl-6">
                {s.points.map((x) => (
                  <li key={x}>{text(x)}</li>
                ))}
              </ul>
            )}
          </section>
        ))}
      </main>
    </>
  );
}
