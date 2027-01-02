# Mise en ligne : Supabase, Render, Cloudflare

Choix et limites : [ADR 0006](adr/0006-hebergement.md). Faire les étapes dans l'ordre. Aucun mot de passe ne va dans le dépôt, qui est public.

Coût prévu (tarifs lus le 2026-12-27) : Supabase 0 $, Render 0 $ (offre gratuite, API et calculs sur la même machine), Cloudflare 0 $ ou 5 $/mois. Pour des clients, prévoir sur Render environ 32 $/mois : API 7 $, service de calcul séparé 25 $.

## 1. Base de données (Supabase)

1. Créer un projet dans une région de l'Union européenne, si possible Francfort (`eu-central-1`), comme Render. Décocher la « Data API » et l'activation automatique de RLS : l'application gère elle-même ses droits. Garder le mot de passe de la base.
2. Ouvrir **Connect**, puis **Session pooler** (port 5432), et noter l'hôte et l'utilisateur.
3. Depuis le dossier du projet :

```powershell
wsl sh wsl-run.sh sh infra/supabase.sh
```

Le script crée les deux rôles et les tables, puis écrit `.env.production` (jamais commité), qui contient `DATABASE_URL`, `DATABASE_ADMIN_URL` et `PROXY_SECRET`. `DATABASE_ADMIN_URL` reste sur votre machine : ne la copier ni dans Render ni dans Cloudflare.

## 2. E-mails

Sans serveur d'envoi, les liens de vérification apparaissent seulement dans les journaux de l'API sur Render : suffisant pour un premier essai, pas pour des utilisateurs. Render gratuit [bloque les ports 25, 465 et 587](https://render.com/changelog/free-web-services-will-no-longer-allow-outbound-traffic-to-smtp-ports) : il faut un fournisseur qui accepte un autre port avec STARTTLS. `render.yaml` règle 2587, celui de Resend. Vérifié le 28 décembre 2026 : un e-mail envoyé depuis Render gratuit par ce port est bien arrivé.

Comparaison du 28 décembre 2026, offres gratuites :

| Fournisseur | Limite gratuite | Autre port (STARTTLS) | Expéditeur |
|---|---|---|---|
| [Brevo](https://www.brevo.com/free-smtp-server) | 300 par jour | 2525 | [domaine à soi nécessaire](https://help.brevo.com/hc/en-us/articles/14925263522578-Comply-with-Gmail-Yahoo-and-Microsoft-s-requirements-for-email-senders) pour une bonne réception |
| [Mailjet](https://www.mailjet.com/products/email-api/smtp-relay) | 200 par jour, 6 000 par mois | 2525 | domaine conseillé |
| [Resend](https://resend.com/docs/knowledge-base/account-quotas-and-limits) (retenu) | 100 par jour, 3 000 par mois | [2587](https://resend.com/docs/send-with-smtp) | domaine obligatoire |

Avec Resend : `SMTP_HOST=smtp.resend.com`, `SMTP_PORT=2587`, `SMTP_USER=resend`, `SMTP_PASSWORD` = une clé API limitée à l'envoi et au domaine, `MAIL_FROM` = `Matprocess <adresse du domaine validé>`. La limite de 100 par jour est partagée par tout le compte Resend, e-mails reçus compris.

Avec Brevo : `SMTP_PORT=2525`, `SMTP_HOST=smtp-relay.brevo.com`, `SMTP_USER` et `SMTP_PASSWORD` = identifiant et clé SMTP du compte, `MAIL_FROM` = une adresse du domaine validé. Une adresse gmail.com ne peut pas être authentifiée : Brevo la remplace par la sienne.

## 3. API et calculs (Render)

**New > Blueprint**, choisir le dépôt et la branche `main` : Render lit [render.yaml](../render.yaml) et demande les valeurs.

| Variable | Valeur |
|---|---|
| `DATABASE_URL` | celle de `.env.production` |
| `PROXY_SECRET` | celle de `.env.production` |
| `APP_BASE_URL` | adresse du site, par exemple `https://matprocess.VOTRE-SOUS-DOMAINE.workers.dev` |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` | étape 2 ; `SMTP_HOST` vide pour un essai |
| `GEMINI_API_KEY` | facultative : copilote (offre payante avant d'ouvrir à des clients) |

**Contrôle décisif** : lancer un calcul simple depuis le site. S'il échoue avec « l'isolement réseau du calcul est indisponible », Render refuse les deux mécanismes d'isolement (espaces de noms et filtre seccomp ; le journal du service donne le motif). S'arrêter là : il faut une machine virtuelle pour les calculs (ADR 0006), pas `RUN_NETWORK_ISOLATION=best_effort`.

Protections réglables par variable d'environnement (valeurs par défaut dans `apps/api/src/industria_api/config.py`) : `MAX_BODY_MB` (2 Mo par requête, à relever pour de gros fichiers STEP), `MAX_ORGANIZATIONS_PER_USER` (3), `MAIL_MAX_PER_EMAIL` (3) et `MAIL_MAX_PER_IP` (20) par demi-heure, `INVITATIONS_PER_DAY` (20 par utilisateur ; 3 par destinataire).

Limites de l'offre gratuite : 512 Mo et un dixième de processeur, donc 19 s pour un calcul simple et 25 s pour une étude par éléments finis de 3 152 nœuds (mesuré le 2026-12-27, isolement actif). Mémoire : 341 Mo au repos et 501 Mo au pic pour 515 nœuds (Render, 2027-01-02) ; depuis, l'API et le worker ne chargent plus les bibliothèques de calcul, soit 163 Mo au repos et environ 320 Mo au pic, mesurés en local. Une étude nettement plus grande peut dépasser la mémoire et faire redémarrer le service. Il se met en veille après 15 minutes sans visite et met plus d'une minute à revenir ; un calcul en cours à ce moment est perdu.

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

Les envois suivants gardent ces valeurs : voir « Mettre à jour ».

## 5. Vérifier

1. La page d'accueil affiche « API opérationnelle ».
2. Créer un compte, lancer un calcul simple puis une étude par éléments finis, télécharger le PDF.
3. Si des pages renvoient l'erreur 1102, la limite gratuite de 10 ms de calcul par requête est dépassée : passer à Workers Paid (5 $/mois).

## Mettre à jour

D'abord la base, puis l'API (**Manual Deploy** sur Render), puis le site :

```powershell
wsl sh wsl-run.sh sh -c 'set -a; . ./.env.production; uv run alembic -c apps/api/alembic.ini upgrade head'
```

```powershell
npm --prefix apps/web run deploy:vinext
```

L'offre gratuite de Supabase ne comprend pas de sauvegarde : avant d'accueillir des utilisateurs, prendre l'offre payante ou planifier des exports.
