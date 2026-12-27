# Mise en ligne : Supabase, Render, Cloudflare

Choix et limites : [ADR 0006](adr/0006-hebergement.md). Faire les étapes dans l'ordre. Aucun mot de passe ne va dans le dépôt, qui est public.

Coût prévu (tarifs lus le 2026-12-27) : Supabase 0 $, Render 32 $/mois (API 7 $, calculs 25 $, facturés à la seconde), Cloudflare 0 $ ou 5 $/mois.

## 1. Base de données (Supabase)

1. Créer un projet dans une région de l'Union européenne, si possible Francfort (`eu-central-1`), comme Render. Décocher la « Data API » et l'activation automatique de RLS : l'application gère elle-même ses droits. Garder le mot de passe de la base.
2. Ouvrir **Connect**, puis **Session pooler** (port 5432), et noter l'hôte et l'utilisateur.
3. Depuis le dossier du projet :

```powershell
wsl sh wsl-run.sh sh infra/supabase.sh
```

Le script crée les deux rôles et les tables, puis écrit `.env.production` (jamais commité), qui contient `DATABASE_URL`, `DATABASE_ADMIN_URL` et `PROXY_SECRET`. `DATABASE_ADMIN_URL` reste sur votre machine : ne la copier ni dans Render ni dans Cloudflare.

## 2. E-mails

Sans serveur d'envoi, les liens de vérification apparaissent seulement dans les journaux de l'API sur Render : suffisant pour un premier essai, pas pour des utilisateurs. Créer un compte chez un fournisseur SMTP et y valider l'adresse d'expédition.

## 3. API et calculs (Render)

**New > Blueprint**, choisir le dépôt et la branche `main` : Render lit [render.yaml](../render.yaml) et demande les valeurs.

| Variable | Valeur |
|---|---|
| `DATABASE_URL` (deux services) | celle de `.env.production` |
| `PROXY_SECRET` | celle de `.env.production` |
| `APP_BASE_URL` | adresse du site, par exemple `https://matprocess.VOTRE-SOUS-DOMAINE.workers.dev` |
| `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` | étape 2 ; `SMTP_HOST` vide pour un essai |
| `GEMINI_API_KEY` | facultative : copilote (offre payante avant d'ouvrir à des clients) |

**Contrôle décisif**, avant d'aller plus loin : dans l'onglet **Shell** de `matprocess-worker`, lancer

```sh
python -c "from industria_api.worker import _isolate; print(_isolate(1536, 1024))"
```

- `network_off` : tout va bien.
- `none` : Render refuse l'isolement réseau, et tous les calculs seraient refusés. S'arrêter là : il faut une machine virtuelle pour le worker (ADR 0006), pas `RUN_NETWORK_ISOLATION=best_effort`.

## 4. Site (Cloudflare)

Créer `apps/web/.env.cloudflare` (jamais commité) avec l'adresse de l'API donnée par Render et le même secret :

```ini
API_URL=https://matprocess-api.onrender.com
PROXY_SECRET=...
```

```powershell
Set-Location apps/web
```

```powershell
npx cf deploy --secrets-file .env.cloudflare
```

Les envois suivants gardent ces valeurs : `npm run deploy:vinext`.

## 5. Vérifier

1. La page d'accueil affiche « API opérationnelle ».
2. Créer un compte, lancer un calcul simple puis une étude par éléments finis, télécharger le PDF.
3. Si des pages renvoient l'erreur 1102, la limite gratuite de 10 ms de calcul par requête est dépassée : passer à Workers Paid (5 $/mois).

## Mettre à jour

D'abord la base, puis l'API et le worker (**Manual Deploy** sur Render), puis le site :

```powershell
wsl sh wsl-run.sh sh -c 'set -a; . ./.env.production; uv run alembic -c apps/api/alembic.ini upgrade head'
```

L'offre gratuite de Supabase ne comprend pas de sauvegarde : avant d'accueillir des utilisateurs, prendre l'offre payante ou planifier des exports.
