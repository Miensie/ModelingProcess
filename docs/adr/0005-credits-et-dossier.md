# ADR 0005 | Crédits de calcul et dossier de simulation

- **Statut :** acceptée
- **Date :** 2026-12-27
- **Décideur :** agent IA pour les choix techniques, soumis à revue du responsable produit

## Contexte

Première moitié de la tranche 1.11 (docs/v2-simulation/08, F14 et F15). Le déploiement et le guide
d'utilisation restent à faire.

## Décisions

| # | Décision | Conséquence |
|---|---|---|
| 1 | **1 crédit = 1 heure de processeur.** Le lancement réserve la durée maximale du run sur un cœur (`RUN_TIMEOUT_S` ou `RUN_TIMEOUT_HEAVY_S`) ; la fin du run remplace la réservation par le temps utilisé, sans jamais la dépasser | Un solde insuffisant refuse le run (402) avant tout calcul |
| 2 | **Un échec est gratuit, un dépassement de délai coûte la réservation** | L'utilisateur ne paie pas nos erreurs ; un calcul trop lourd n'est pas gratuit |
| 3 | **Solde déduit des runs** (`credits_granted` moins la somme de `simulation_runs.credits`), au lieu de la table `credit_ledger` prévue au livrable 4 | Rien à resynchroniser ; un vrai journal deviendra nécessaire avec les achats et les crédits qui expirent |
| 4 | **Attribution par `grant_credits()`**, réservée au rôle propriétaire de la base et inscrite au journal d'audit ; l'application ne peut pas modifier `credits_granted` | Une faille de l'API ne permet pas de s'attribuer des crédits |
| 5 | **5 crédits à la création d'une organisation** | Valeur provisoire, à fixer avec l'offre Découverte |
| 6 | **Un seul fil BLAS par calcul** (`OPENBLAS_NUM_THREADS=1`) | Le noyau refuse l'isolement réseau d'un processus à plusieurs fils : sans ce réglage, tous les calculs échouaient avec `RUN_NETWORK_ISOLATION=required`. Le coût maximal reste aussi égal à la durée |
| 7 | **Un dossier PDF pour toutes les études** : hypothèses, équations, valeurs et sources, géométrie, maillage, résultats, diagnostics, incertitudes non évaluées, limites, versions | Le dossier dit ce qui n'a pas été vérifié |

## Limites connues

- Les appels au modèle de langage du copilote ne sont pas décomptés.
- L'estimation affichée est un plafond, pas une prévision de durée.
- Le PDF est produit dans l'API ; au-delà de 20 000 triangles visibles, la carte du champ est remplacée par une mention.
- L'étude de convergence, les incertitudes et le calage existent dans `sim-core` mais ne sont pas proposés dans l'interface : le dossier l'indique.
