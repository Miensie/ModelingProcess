# ADR 0006 | Hébergement : Cloudflare, Render et Supabase

- **Statut :** acceptée, sous réserve du contrôle d'isolement sur Render
- **Date :** 2026-12-27
- **Décideur :** responsable produit pour les hébergeurs ; agent IA pour les choix techniques, soumis à revue

## Contexte

Le responsable produit a choisi Cloudflare pour le site, Render pour l'API et les calculs, Supabase pour la base. Cela remplace la décision 4 de l'[ADR 0001](0001-decisions-fondatrices.md) (Scaleway ou OVHcloud).

## Décisions

| # | Décision | Conséquence |
|---|---|---|
| 1 | **Supabase sert seulement de PostgreSQL.** Mêmes rôles qu'en local (`industria_owner`, `industria_app`) ; l'API REST de Supabase n'a aucun accès au schéma | Les politiques RLS restent les mêmes, l'application n'est pas liée à Supabase |
| 2 | **Le rôle propriétaire n'est jamais donné à Render** ; les migrations se lancent à la main avant le déploiement | Une faille de l'API ne donne pas la structure de la base ; le déploiement automatique est coupé |
| 3 | **Site converti avec vinext** (outil recommandé par Cloudflare, encore en bêta). Next.js reste utilisable à côté | Les deux constructions sont contrôlées en CI |
| 4 | **Le site relaie `/api`** (`src/proxy.ts`) et transmet l'adresse du visiteur avec un secret partagé | La limite de tentatives de connexion par adresse reste juste et ne se contourne pas par un en-tête falsifié |
| 5 | **Deux processus de calcul sur une instance de 2 Go**, 1,5 Go au plus pour les éléments finis | Moins que les 4 Go locaux : les grands maillages peuvent être refusés |

## Limites connues

- **Isolement réseau des calculs sur Render : deux mécanismes.** Les espaces de noms du noyau, accordés le 2026-12-27, ne l'étaient plus le 2027-01-01. Le worker pose alors un filtre seccomp, sans privilège, qui refuse toute création de connexion et vaut aussi pour le mailleur. Si les deux manquent, le calcul est refusé : il faudrait une machine virtuelle.
- Render, Supabase et Cloudflare sont des sociétés américaines. Les données sont stockées dans l'UE, mais l'argument de souveraineté de l'ADR 0001 ne tient plus.
- L'API reste joignable directement sur son adresse Render ; ses contrôles d'accès s'appliquent de la même façon.
