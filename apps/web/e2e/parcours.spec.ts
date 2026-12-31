import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { copilotModel } from "./copilot-model";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Browser, type Page } from "@playwright/test";

// Dossier où l'API dépose les e-mails (MAIL_OUTBOX), relatif à apps/web.
const OUTBOX =
  process.env.E2E_OUTBOX ?? join(import.meta.dirname, "..", "..", "..", ".outbox");
const PASSWORD = "parcours-e2e-phrase-longue";

/** 0 violation « serious » ou « critical » (critère d'acceptation, docs/03). */
async function expectAccessible(page: Page, where: string) {
  // Next 16 diffuse <title> après la navigation : sans cette attente, axe peut passer avant.
  await expect(page).toHaveTitle(/\S/);
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  const blocking = violations
    .filter((v) => v.impact === "serious" || v.impact === "critical")
    .map(
      (v) =>
        `${v.id} (${v.impact}) : ${v.help}\n  ${v.nodes.map((n) => n.target.join(" ")).join("\n  ")}`,
    );
  expect(blocking, `Accessibilité, ${where}`).toEqual([]);
}

/** Lien du dernier e-mail envoyé à `to` dont le sujet contient `subject`. */
async function linkFromOutbox(to: string, subject: string): Promise<string> {
  for (let attempt = 0; attempt < 50; attempt++) {
    const mails = readdirSync(OUTBOX, { withFileTypes: true })
      .filter((f) => f.isFile())
      .map(
        (f) =>
          JSON.parse(readFileSync(join(OUTBOX, f.name), "utf-8")) as {
            to: string;
            subject: string;
            body: string;
          },
      )
      .filter((m) => m.to === to && m.subject.includes(subject));
    const match = mails.at(-1)?.body.match(/https?:\/\/\S+/);
    if (match) return new URL(match[0]).pathname + new URL(match[0]).search;
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error(`Aucun e-mail « ${subject} » pour ${to} dans ${OUTBOX}`);
}

async function waitForRun(page: Page) {
  // Un run en échec s'affiche en alerte : la chercher aussi, pour que le test montre l'erreur.
  await expect(
    page
      .getByRole("status")
      .or(page.getByRole("alert"))
      .filter({ hasText: /Réussi|Échec|Délai/ }),
  ).toContainText("Réussi", {
    timeout: 90_000,
  });
}

const HEADERS = { "X-Requested-With": "industria" };

/** Compte vérifié, créé par l'API, et sa page (contexte de navigateur séparé). */
async function signup(browser: Browser, who: string, stamp: string) {
  const page = await (await browser.newContext()).newPage();
  const email = `${who.toLowerCase()}-${stamp}@example.com`;
  await page.request.post("/api/auth/signup", {
    headers: HEADERS,
    data: { name: who, email, password: PASSWORD, organization_name: `Labo ${who}` },
  });
  const token = new URLSearchParams((await linkFromOutbox(email, "Confirmez")).split("?")[1]).get("token");
  await page.request.post("/api/auth/verify-email", { headers: HEADERS, data: { token, password: PASSWORD } });
  return { page, email };
}

test("parcours complet : compte, étude, deux scénarios, comparaison, exports", async ({
  page,
}, info) => {
  const email = `e2e-${info.project.name}-${Date.now()}@example.com`;
  // Une page qui charge ce que la politique de sécurité (next.config.ts) interdit.
  const blocked: string[] = [];
  page.on("console", (m) => {
    if (m.text().includes("Content Security Policy")) blocked.push(m.text());
  });

  await page.goto("/inscription");
  await expectAccessible(page, "inscription");
  await page.getByLabel("Nom complet").fill("Ingénieure E2E");
  await page.getByLabel("Adresse e-mail").fill(email);
  await page.getByLabel("Nom de votre organisation").fill("Labo E2E");
  await page.getByLabel("Mot de passe", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Créer mon compte" }).click();
  await expect(
    page.getByRole("heading", { name: "Vérifiez votre boîte de réception" }),
  ).toBeVisible();

  await page.goto(await linkFromOutbox(email, "Confirmez"));
  await expectAccessible(page, "vérification d'e-mail");
  await page.getByLabel("Mot de passe", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Confirmer mon adresse" }).click();
  await expect(page.getByText("Adresse confirmée")).toBeVisible();

  await page.goto("/connexion");
  await expectAccessible(page, "connexion");
  await page.getByLabel("Adresse e-mail").fill(email);
  await page.getByLabel("Mot de passe", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Se connecter" }).click();
  await expect(
    page.getByRole("heading", { name: "Projets", level: 1 }),
  ).toBeVisible();
  await expectAccessible(page, "projets");

  await page.getByLabel("Nom du projet").fill("Pasteurisation E2E");
  await page.getByRole("button", { name: "Créer le projet" }).click();
  await expect(
    page.getByRole("heading", { name: "Pasteurisation E2E", level: 1 }),
  ).toBeVisible();
  await expectAccessible(page, "projet");

  await page.getByLabel("Nom de l'étude").fill("Cuve T-101");
  await page.getByRole("button", { name: "Créer l'étude" }).click();
  await expect(
    page.getByRole("heading", { name: "Cuve T-101", level: 1 }),
  ).toBeVisible();
  await expectAccessible(page, "studio");

  // Scénario de référence.
  await page.getByRole("button", { name: "Créer et simuler" }).click();
  await waitForRun(page);
  await expect(page.getByRole("figure")).toHaveCount(1);
  await expectAccessible(page, "résultats");

  // Second scénario : chauffe portée à 80 kW.
  await page
    .getByRole("navigation", { name: "Fil d'Ariane" })
    .getByRole("link", { name: "Cuve T-101" })
    .click();
  await page.getByLabel("Nom du scénario").fill("Chauffe 80 kW");
  await page.getByText("Modifier des paramètres pour ce scénario").click();
  await page
    .getByLabel(/Puissance de chauffe/)
    .nth(1)
    .fill("80000");
  await page.getByRole("button", { name: "Créer et simuler" }).click();
  await waitForRun(page);
  const runUrl = page.url();

  // Comparaison avec la référence.
  await page.getByRole("button", { name: "Comparer" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText(
    "Comparaison",
  );
  const changes = page.getByRole("table", { name: "Entrées qui diffèrent" });
  await expect(changes.getByRole("row")).toHaveCount(2); // en-tête + Q_heat
  await expect(changes).toContainText("Q_heat");
  await expectAccessible(page, "comparaison");

  // Exports : CSV et rapport PDF.
  const runId = runUrl.split("/runs/")[1];
  const csv = await page.request.get(`/api/runs/${runId}/export.csv`);
  expect(csv.ok()).toBe(true);
  expect((await csv.text()).split("\n")[0]).toBe("t [s],T [K]\r");
  const pdf = await page.request.get(`/api/runs/${runId}/report.pdf`);
  expect(pdf.headers()["content-type"]).toBe("application/pdf");
  expect((await pdf.body()).subarray(0, 4).toString()).toBe("%PDF");

  // Échangeur M2 : modèle stationnaire, profils le long de x et vue 3D.
  await page
    .getByRole("navigation", { name: "Fil d'Ariane" })
    .getByRole("link", { name: "Projets" })
    .click();
  await page.getByRole("link", { name: "Pasteurisation E2E" }).click();
  await page.getByLabel("Nom de l'étude").fill("Échangeur E-201");
  await page
    .getByLabel("Modèle de la bibliothèque")
    .selectOption({ label: "Échangeur thermique contre-courant (ε-NTU)" });
  // Échec intermittent en CI ici (2026-12-21) : vérifie que le formulaire n'a pas été vidé.
  await expect(page.getByLabel("Nom de l'étude")).toHaveValue(
    "Échangeur E-201",
  );
  await page.getByRole("button", { name: "Créer l'étude" }).click();
  await expect(page).toHaveURL(/\/etudes\//);
  await expect(
    page.getByRole("heading", { name: "Échangeur E-201", level: 1 }),
  ).toBeVisible();
  await expect(page.getByLabel("Horizon (h)")).toHaveCount(0);
  await page.getByRole("button", { name: "Créer et simuler" }).click();
  await waitForRun(page);
  await expect(
    page.getByRole("table", { name: "Grandeurs calculées" }),
  ).toContainText("Puissance");
  const position = page.getByLabel("Position le long de l'échangeur");
  await position.focus();
  await page.keyboard.press("End");
  await expect(page.getByText(/^x = 3 m : fluide chaud/)).toBeVisible();
  await expectAccessible(page, "résultats M2 et vue 3D");

  // Étude avancée : modèle de départ, valeur modifiée dans l'arbre, version 2, calcul.
  await page
    .getByRole("navigation", { name: "Fil d'Ariane" })
    .getByRole("link", { name: "Projets" })
    .click();
  await page.getByRole("link", { name: "Pasteurisation E2E" }).click();
  await page.getByLabel("Intitulé de l'étude avancée").fill("Cinétique E2E");
  await page.getByLabel("Point de départ").selectOption("cinetique");
  await page.getByRole("button", { name: "Créer depuis le point de départ" }).click();
  await expect(
    page.getByRole("heading", { name: "Cinétique E2E", level: 1 }),
  ).toBeVisible();
  const tree = page.getByRole("navigation", { name: "Arbre du modèle" });
  await tree.getByRole("button", { name: "Espèces" }).click();
  await page.getByRole("group", { name: "A", exact: true }).getByLabel("Valeur").fill("20");
  await page.getByRole("group", { name: "A", exact: true }).getByLabel("Source").selectOption("user");
  await expect(page.getByText(/Solde : [\d,]+ crédits/).locator("visible=true").first()).toBeVisible();
  await expectAccessible(page, "éditeur d'étude avancée");
  await page.getByRole("button", { name: "Enregistrer la version 2" }).click();
  await expect(page.getByText(/version 2 du/)).toBeVisible();
  await page.getByRole("button", { name: "Lancer le calcul" }).click();
  await waitForRun(page);
  await expect(page.getByRole("figure")).toHaveCount(2); // concentrations, puis température
  await expectAccessible(page, "run d'étude avancée");

  // Éléments finis : D5, le moule, calculé puis son champ de température affiché.
  await page
    .getByRole("navigation", { name: "Fil d'Ariane" })
    .getByRole("link", { name: "Projets" })
    .click();
  await page.getByRole("link", { name: "Pasteurisation E2E" }).click();
  await page.getByLabel("Intitulé de l'étude avancée").fill("Moule E2E");
  await page.getByLabel("Point de départ").selectOption("moule");
  await page.getByRole("button", { name: "Créer depuis le point de départ" }).click();
  await expect(page.getByRole("heading", { name: "Moule E2E", level: 1 })).toBeVisible();
  // Eau des canaux à 60 °C au lieu de 20 °C : le cours donne 37,5 s (§12.3.4).
  const moule = page.getByRole("navigation", { name: "Arbre du modèle" });
  for (const canal of ["canaux_bas", "canaux_haut"]) {
    await moule.getByRole("button", { name: `${canal} (convection)` }).click();
    await page.getByRole("group", { name: "Valeur" }).getByLabel("Valeur").fill("60");
  }
  await page.getByRole("button", { name: "Enregistrer la version 2" }).click();
  await expect(page.getByText(/\(fem\) · version 2 du/)).toBeVisible();
  await page.getByRole("button", { name: "Lancer le calcul" }).click();
  await waitForRun(page);
  await expect(page.getByRole("img", { name: /Champ « Température »/ })).toBeVisible();
  // Cours : pas de 0,25 s ; ici le franchissement est interpolé dans le pas (37,36 s).
  await expect(page.getByText(/^37,[2-5]\d* s$/)).toBeVisible();
  await expect(page.getByText(/crédit utilisé/).locator("visible=true")).toBeVisible();
  const [dossier] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("link", { name: "Télécharger le dossier de simulation (PDF)" }).click(),
  ]);
  expect(readFileSync(await dossier.path()).subarray(0, 4).toString()).toBe("%PDF");
  await expectAccessible(page, "champ éléments finis");

  // Source interne remplacée par une loi dans l'éditeur, puis champ parcouru dans le temps.
  await page
    .getByRole("navigation", { name: "Fil d'Ariane" })
    .getByRole("link", { name: "Projets" })
    .click();
  await page.getByRole("link", { name: "Pasteurisation E2E" }).click();
  await page.getByLabel("Intitulé de l'étude avancée").fill("Barreau E2E");
  await page.getByLabel("Point de départ").selectOption("barreau");
  await page.getByRole("button", { name: "Créer depuis le point de départ" }).click();
  await expect(page.getByRole("heading", { name: "Barreau E2E", level: 1 })).toBeVisible();
  const barreau = page.getByRole("navigation", { name: "Arbre du modèle" });
  await barreau.getByRole("button", { name: /^Sources internes/ }).click();
  await page.getByRole("region", { name: "Propriétés" }).getByRole("button", { name: "acier" }).click();
  await page.getByRole("button", { name: "Remplacer « Valeur » par une loi" }).click();
  await page.getByRole("textbox", { name: "expression" }).fill("0*a*T/T");
  await expectAccessible(page, "loi d'une source");
  if (process.env.E2E_SHOTS)
    await page.screenshot({ path: join(process.env.E2E_SHOTS, "loi.png"), fullPage: true });
  await page.getByRole("button", { name: "Enregistrer la version 2" }).click();
  await expect(page.getByText(/\(fem\) · version 2 du/).locator("visible=true")).toBeVisible();
  await page.getByRole("button", { name: "Lancer le calcul" }).click();
  await waitForRun(page);
  // Source nulle : le barreau reste à la température du milieu, 30 °C.
  await expect(page.getByText(/^303,15 K$/).locator("visible=true").first()).toBeVisible();
  const instant = page.getByRole("slider", { name: /^Instant/ });
  await instant.fill("0");
  await expect(page.getByText("Instant : t = 0 s")).toBeVisible();
  await expectAccessible(page, "champ au cours du temps");
  if (process.env.E2E_SHOTS)
    await page.screenshot({ path: join(process.env.E2E_SHOTS, "champ-temps.png"), fullPage: true });

  // D1 dans l'interface : seuil passé à 80 °C, temps exact 4,4154 s (série de Fourier, §5.4).
  await page
    .getByRole("navigation", { name: "Fil d'Ariane" })
    .getByRole("link", { name: "Projets" })
    .click();
  await page.getByRole("link", { name: "Pasteurisation E2E" }).click();
  await page.getByLabel("Intitulé de l'étude avancée").fill("Granulé E2E");
  await page.getByLabel("Point de départ").selectOption("granule");
  await page.getByRole("button", { name: "Créer depuis le point de départ" }).click();
  await expect(page.getByRole("heading", { name: "Granulé E2E", level: 1 })).toBeVisible();
  await page
    .getByRole("navigation", { name: "Arbre du modèle" })
    .getByRole("button", { name: "Seuil" })
    .click();
  await page.getByRole("group", { name: "Valeur" }).getByLabel("Valeur").fill("80");
  await page.getByRole("button", { name: "Enregistrer la version 2" }).click();
  await expect(page.getByText(/\(heat1d\) · version 2 du/)).toBeVisible();
  await page.getByRole("button", { name: "Lancer le calcul" }).click();
  await waitForRun(page);
  await expect(page.getByText(/^4,41[56]\d* s$/)).toBeVisible();

  // Copilote : modèle de langage scripté (voir copilot-model.ts), API, worker et site réels.
  if (process.env.E2E_COPILOT) {
    const model = await copilotModel();
    try {
      const granule = page.url();
      await page.getByRole("button", { name: "Copilote" }).click();
      const panel = page.getByRole("complementary", { name: "Copilote" });
      await expectAccessible(page, "copilote, panneau vide");
      await panel
        .getByLabel("Votre message")
        .fill("Décroissance A -> à 25 °C, k = 0,01 1/s, A initial 1 mol/m³, sur 100 s.");
      await panel.getByRole("button", { name: "Envoyer" }).click();
      await expect(panel.getByText("version 1), scénario « Référence »")).toBeVisible();
      await panel.getByText("Valeurs écrites par le copilote, à vérifier").click();
      await expect(panel.getByText(/parameters\.k = 0,01 1\/s/)).toBeVisible();
      expect(page.url()).toBe(granule); // rien n'est lancé sans confirmation
      await expectAccessible(page, "copilote, lancement à confirmer");
      await panel.getByRole("button", { name: "Confirmer et lancer" }).click();
      await expect(page).not.toHaveURL(granule);
      await waitForRun(page);
      await panel.getByLabel("Votre message").fill("Que vaut A à la fin ?");
      await panel.getByRole("button", { name: "Envoyer" }).click();
      await expect(panel.getByText("A vaut 0.368 mol/m³, contre 42.17 attendu.")).toBeVisible();
      await expect(panel.getByText("à vérifier : 42.17")).toBeVisible();
      await expectAccessible(page, "copilote, réponse");
      // Téléphone : l'en-tête tient dans la largeur.
      await page.setViewportSize({ width: 390, height: 780 });
      await expect(page.getByRole("button", { name: "Se déconnecter" })).toBeInViewport({ ratio: 1 });
      await page.setViewportSize({ width: 1280, height: 720 });
      await panel.getByRole("button", { name: "Fermer" }).click();
      await expect(panel).toHaveCount(0);
      await page.goto(granule);
    } finally {
      model.close();
    }
  }

  // Anglais : bascule depuis l'en-tête, la page se recharge dans la langue choisie.
  await page.getByRole("button", { name: "English" }).click();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(page.getByText(/^4\.41[56]\d* s$/)).toBeVisible(); // point décimal
  await expect(
    page.getByText("Computed quantities (SI units)").locator("visible=true"),
  ).toBeVisible();
  await expectAccessible(page, "run en anglais");
  await page
    .getByRole("navigation", { name: "Breadcrumb" })
    .getByRole("link", { name: "Projects" })
    .click();
  await expect(page.getByRole("heading", { name: "Projects", level: 1 })).toBeVisible();
  await expectAccessible(page, "projets en anglais");
  await page.getByRole("button", { name: "Français" }).click();
  await expect(page.getByRole("heading", { name: "Projets", level: 1 })).toBeVisible();
  expect(blocked, "Politique de sécurité du contenu").toEqual([]);
});

test("accueil : granulé calculé, accessible, sans débordement sur téléphone", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.locator("main canvas").first()).toBeVisible();
  await page.getByRole("slider", { name: "Temps depuis l'immersion" }).fill("4.4");
  // Série de Fourier de l'étude D1 : le cœur passe sous 80 °C à 4,42 s.
  await expect(page.locator("dd").nth(1)).toHaveText("80 °C");
  await expectAccessible(page, "accueil");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
});

test("un formulaire envoyé avant l'activation de la page ne met rien dans l'adresse", async ({ page }) => {
  await page.route("**/*.js*", () => undefined); // scripts jamais reçus
  for (const path of ["/connexion", "/inscription"]) {
    await page.goto(path, { waitUntil: "commit" });
    const password = page.getByLabel("Mot de passe", { exact: true });
    await password.fill("factice-factice-factice");
    await expect(page.locator("main button[type=submit]")).toBeDisabled();
    await password.press("Enter");
    await page.waitForTimeout(500);
    expect(new URL(page.url()).search).toBe("");
  }
});

test("équipe : inviter, rejoindre, changer de rôle et d'organisation", async ({ browser }, info) => {
  const stamp = `${info.project.name}-${Date.now()}`;
  const login = async (page: Page, email: string) => {
    await page.getByRole("textbox", { name: "Adresse e-mail" }).fill(email);
    await page.getByRole("textbox", { name: "Mot de passe" }).fill(PASSWORD);
    await page.getByRole("button", { name: "Se connecter" }).click();
  };
  const [{ page: ada, email: adaEmail }, { page: bob, email: bobEmail }] = [
    await signup(browser, "Ada", stamp),
    await signup(browser, "Bob", stamp),
  ];

  await ada.goto("/connexion");
  await login(ada, adaEmail);
  await ada.getByRole("link", { name: "Équipe" }).click();
  await ada.getByRole("textbox", { name: "Adresse e-mail" }).fill(bobEmail);
  await ada.getByLabel("Rôle", { exact: true }).selectOption("viewer");
  await ada.getByRole("button", { name: "Envoyer l'invitation" }).click();
  await expect(ada.getByText(`Invitation envoyée à ${bobEmail}`)).toBeVisible();
  await expectAccessible(ada, "équipe");

  // Sans session : la connexion garde l'invitation.
  await bob.goto(await linkFromOutbox(bobEmail, "Invitation"));
  await expectAccessible(bob, "invitation");
  await bob.getByRole("button", { name: "Accepter l'invitation" }).click();
  await expect(bob.getByText("Connectez-vous avec l'adresse invitée.")).toBeVisible();
  await login(bob, bobEmail);
  await bob.getByRole("button", { name: "Accepter l'invitation" }).click();
  await expect(bob.getByRole("heading", { name: "Projets", level: 1 })).toBeVisible();
  await bob.getByRole("link", { name: "Équipe" }).click();
  await expect(bob.getByRole("heading", { name: "Membres de Labo Ada" })).toBeVisible();
  await expect(bob.getByRole("button", { name: "Envoyer l'invitation" })).toHaveCount(0);

  await ada.reload();
  await ada.getByLabel("Rôle de Bob", { exact: true }).selectOption("engineer");
  await ada.getByRole("button", { name: "Enregistrer le rôle de Bob" }).click();
  await expect(ada.getByRole("button", { name: "Enregistrer le rôle de Bob" })).toBeEnabled();
  await bob.reload();
  await expect(bob.getByRole("listitem").filter({ hasText: bobEmail })).toContainText("Ingénieur");

  // Le dernier propriétaire ne peut pas partir ; un membre peut être retiré.
  ada.on("dialog", (d) => void d.accept());
  await ada.getByRole("button", { name: "Quitter" }).click();
  await expect(ada.getByRole("alert").filter({ hasText: "au moins un propriétaire" })).toBeVisible();
  await ada.getByRole("button", { name: "Retirer Bob" }).click();
  await expect(ada.getByText(bobEmail)).toHaveCount(0);
  await bob.reload();
  await expect(bob.getByText("Vous n'avez pas d'organisation active")).toBeVisible();
  await bob.getByRole("button", { name: "Changer" }).click();
  await expect(bob.getByRole("heading", { name: "Membres de Labo Bob" })).toBeVisible();
  await bob.getByLabel("Nom de l'organisation").fill("Labo Robert");
  await bob.getByRole("button", { name: "Renommer" }).click();
  await expect(bob.getByRole("heading", { name: "Membres de Labo Robert" })).toBeVisible();

  await bob.goto("/guide");
  await expect(bob.getByRole("heading", { name: "Guide de démarrage", level: 1 })).toBeVisible();
  await expectAccessible(bob, "guide");
});

test("analyses : les six types, du formulaire au résultat", async ({ browser }, info) => {
  const { page, email } = await signup(browser, "Cleo", `${info.project.name}-${Date.now()}`);
  const post = async (path: string, data: unknown) => {
    const r = await page.request.post(`/api${path}`, { headers: HEADERS, data });
    expect(r.ok(), `${path} : ${r.status()}`).toBe(true);
    return r;
  };
  await post("/auth/login", { email, password: PASSWORD });
  const project = await (await post("/projects", { name: "Analyses", sector: "chemical" })).json();
  const templates = JSON.parse(
    readFileSync(join(import.meta.dirname, "..", "src", "lib", "spec-templates.json"), "utf-8"),
  ) as { id: string; spec: unknown }[];
  const study = async (id: string) => {
    const spec = templates.find((x) => x.id === id)!.spec;
    const r = await post(`/projects/${project.id}/spec-studies`, { name: id, spec });
    return `/etudes/${(await r.json()).id}`;
  };
  const kinetics = await study("cinetique");
  const launch = page.getByRole("button", { name: "Lancer l'analyse" });
  // page.goto : un seul formulaire dans la page, Next garde sinon les pages précédentes cachées.
  const start = async (url: string, kind: string) => {
    await page.goto(url);
    await page.getByLabel("Type d'analyse").selectOption(kind);
  };
  const finish = async (kind: string) => {
    await launch.click();
    await expect(page).toHaveURL(/\/runs\//);
    await waitForRun(page);
    await expect(page.locator("figure svg").first()).toBeVisible();
    await expectAccessible(page, `résultat, ${kind}`);
    await page.setViewportSize({ width: 375, height: 812 });
    await expect
      .poll(() => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), {
        message: `${kind} : débordement sur téléphone`,
      })
      .toBeLessThanOrEqual(0);
    if (process.env.E2E_SHOTS)
      await page.screenshot({ path: join(process.env.E2E_SHOTS, `tel-${kind}.png`), fullPage: true });
    await page.setViewportSize({ width: 1280, height: 720 });
    if (process.env.E2E_SHOTS)
      await page.screenshot({ path: join(process.env.E2E_SHOTS, `${info.project.name}-${kind}.png`), fullPage: true });
  };
  const factor = (n: number) => page.getByRole("group", { name: `Grandeur ${n}` });
  const k1 = "model.reactions.0.rate.parameters.k1";
  const k2 = "model.reactions.1.rate.parameters.k2";

  // Balayage, puis estimation d'un point par la surface de réponse.
  await start(kinetics, "design");
  await expect(launch).toBeDisabled(); // aucune borne choisie à la place de l'utilisateur
  await factor(1).getByLabel("Grandeur", { exact: true }).selectOption(k1);
  await factor(1).getByRole("button", { name: "±20 %" }).click();
  await expectAccessible(page, "formulaire d'analyse");
  await finish("design");
  await expect(page.getByRole("group", { name: "Estimer un point" })).toContainText("±");

  await start(kinetics, "sensitivity");
  await page.getByLabel(/^Méthode/).selectOption("sobol");
  await page.getByLabel("Tirages de base").selectOption("32");
  await factor(1).getByLabel("Grandeur", { exact: true }).selectOption(k1);
  await factor(1).getByRole("button", { name: "±20 %" }).click();
  await page.getByRole("button", { name: "Ajouter une grandeur" }).click();
  await factor(2).getByLabel("Grandeur", { exact: true }).selectOption(k2);
  await factor(2).getByRole("button", { name: "±20 %" }).click();
  await finish("sensitivity");

  await start(kinetics, "uncertainty");
  await factor(1).getByLabel("Grandeur", { exact: true }).selectOption(k1);
  await factor(1).getByLabel("Écart type").fill("0,0002");
  await page.getByLabel("Nombre de tirages").fill("50");
  await page.getByRole("button", { name: "Ajouter une limite" }).click();
  await page.getByLabel("Valeur limite").fill("0,01");
  await finish("uncertainty");
  await expect(page.getByRole("table", { name: /Part des tirages/ })).toContainText("%");

  // Durée qui donne le plus de B : ln(k1/k2)/(k1−k2) = 924,2 s exactement.
  await start(kinetics, "optimization");
  await factor(1).getByLabel("Grandeur", { exact: true }).selectOption("study.horizon");
  await factor(1).getByLabel(/^De /).fill("200");
  await factor(1).getByLabel(/^À /).fill("4000");
  await page.getByLabel("Résultat 1", { exact: true }).selectOption("B");
  await page.getByLabel("Sens de l'objectif 1").selectOption("max");
  await page.getByLabel("Nombre maximal de calculs").fill("60");
  await finish("optimization");
  await expect(page.getByRole("table", { name: "Conditions" })).toContainText(/92[345]/);
  await page.getByRole("button", { name: "Créer une version avec ces valeurs" }).click();
  await expect(page).toHaveURL(new RegExp(kinetics));
  await expect(page.getByText(/version 2 du .*Optimum calculé le/)).toBeVisible();
  await expect(page.getByRole("region", { name: "Historique des calculs" }).getByRole("listitem")).toHaveCount(4);

  // Calage : mesures de A avec k1 = 0,003 1/s, au lieu de 0,002.
  await start(await study("cinetique"), "calibration");
  await factor(1).getByLabel("Grandeur", { exact: true }).selectOption(k1);
  await factor(1).getByLabel(/^De /).fill("0,0001");
  await factor(1).getByLabel(/^À /).fill("0,01");
  await page.getByLabel("Identification du jeu de mesures").fill("Essai E2E");
  const rows = [0, 200, 400, 800, 1600].map((s) => `${s},${(10 * Math.exp(-0.003 * s)).toFixed(4)}`);
  await page.getByLabel("Contenu du fichier").fill(["t [s],A [mol/m**3]", ...rows].join("\n"));
  await finish("calibration");
  await expect(page.getByRole("table", { name: /Sur 5 mesures/ })).toContainText(/0,00(3|2999|3000)/);

  await start(await study("granule"), "convergence");
  await page.getByLabel("Erreur acceptée").fill("0,05");
  await finish("convergence");
  await expect(page.getByText(/Erreur estimée à .* sous la tolérance/)).toBeVisible();
});

test("matériaux : fiche publique, fiche de l'organisation, étude remplie et calculée", async ({ browser }, info) => {
  const { page, email } = await signup(browser, "Mado", `${info.project.name}-${Date.now()}`);
  const post = async (path: string, data: unknown) => {
    const r = await page.request.post(`/api${path}`, { headers: HEADERS, data });
    expect(r.ok(), `${path} : ${r.status()}`).toBe(true);
    return r;
  };
  await post("/auth/login", { email, password: PASSWORD });
  const shot = async (name: string) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await expect
      .poll(() => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), {
        message: `${name} : débordement sur téléphone`,
      })
      .toBeLessThanOrEqual(0);
    if (process.env.E2E_SHOTS)
      await page.screenshot({ path: join(process.env.E2E_SHOTS, `tel-${name}.png`), fullPage: true });
    await page.setViewportSize({ width: 1280, height: 720 });
    if (process.env.E2E_SHOTS)
      await page.screenshot({ path: join(process.env.E2E_SHOTS, `${info.project.name}-${name}.png`), fullPage: true });
  };

  // Catalogue : recherche sans accent, valeur à 25 °C, source d'origine.
  await page.goto("/materiaux");
  await page.getByLabel("Rechercher").fill("eau liquide");
  await expect(page.getByRole("status").filter({ hasText: /: 1$/ })).toBeVisible();
  await page.getByLabel("Rechercher").fill("");
  await expectAccessible(page, "liste des matériaux");
  await shot("materiaux");
  await page.goto("/materiaux/eau-liquide");
  await page.getByLabel("Température [°C]").fill("25");
  await page.getByRole("button", { name: "Calculer" }).click();
  await expect(page.getByRole("row", { name: /Masse volumique/ })).toContainText("996,9");
  await expect(page.locator("figure svg").first()).toBeVisible();
  await expectAccessible(page, "fiche d'un matériau");
  await shot("fiche");

  // Fiche de l'organisation : table collée, erreur claire sans source, puis création.
  await page.goto("/materiaux/nouveau");
  await page.getByLabel("Nom du matériau").fill("Résine maison");
  await page.getByLabel("Grandeur").selectOption("conductivity");
  await page.getByLabel("Forme").selectOption("points");
  await page.getByLabel("Table", { exact: true }).fill("293.15 ; 0,2\n373.15 ; 0,3");
  await page.getByLabel("Source", { exact: true }).fill("Rapport d'essai 12");
  await expectAccessible(page, "nouvelle fiche");
  await shot("nouvelle-fiche");
  await page.getByRole("button", { name: "Créer la fiche" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Résine maison" })).toBeVisible();
  await page.getByRole("button", { name: "Modifier (nouvelle version)" }).click();
  await page.getByRole("textbox", { name: "Composition" }).fill("époxy");
  await page.getByRole("button", { name: "Enregistrer une nouvelle version" }).click();
  await expect(page.getByText("version 2 · époxy")).toBeVisible();

  // Étude 1D remplie avec les lois d'une fiche, puis calculée.
  const project = await (await post("/projects", { name: "Matériaux", sector: "chemical" })).json();
  const user = (value: number, unit: string) => ({ value, unit, source: "user" });
  const spec = {
    model: {
      kind: "heat1d", geometry: "slab", size: user(10, "mm"),
      conductivity: user(1, "W/(m*K)"), density: user(1000, "kg/m**3"), heat_capacity: user(1000, "J/(kg*K)"),
      initial_temperature: user(600, "degC"),
      inner: { kind: "symmetry" }, outer: { kind: "temperature", temperature: user(30, "degC") }, cells: 20,
    },
    study: { horizon: user(5, "s"), n_points: 5 },
  };
  const study = await (await post(`/projects/${project.id}/spec-studies`, { name: "Plaque", spec })).json();
  await page.goto(`/etudes/${study.id}`);
  await page.getByRole("navigation", { name: "Arbre du modèle" }).getByRole("button", { name: "Modèle", exact: true }).click();
  await page.getByRole("button", { name: "Remplir depuis la base de matériaux" }).click();
  await page.getByLabel("Matériau", { exact: true }).selectOption("inox-304l");
  await page.getByLabel("Garder la variation avec la température (loi)").check();
  await expectAccessible(page, "choix d'un matériau");
  await shot("choix");
  await page.getByRole("button", { name: "Remplir", exact: true }).click();
  await expect(page.getByText(/Propriétés remplies depuis/)).toBeVisible();
  await page.getByRole("button", { name: /Enregistrer la version/ }).click();
  await expect(page.getByText(/version 2 du/)).toBeVisible();
  const saved = await (await page.request.get(`/api/studies/${study.id}`)).json();
  const law = saved.latest_version.spec.model.conductivity;
  expect(law.source).toBe("material_db");
  expect(law.valid.T).toEqual([298.15, 1700]);
  await page.getByRole("button", { name: "Lancer le calcul" }).click();
  await expect(page).toHaveURL(/\/runs\//);
  await waitForRun(page);
});
