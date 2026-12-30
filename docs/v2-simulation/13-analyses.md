# 13 | Analyses : plans d'expériences, sensibilité, incertitudes, optimisation, convergence, calage

> Module 8 du prompt. Code : `packages/sim-core/src/sim_core/analysis.py` (méthodes), `packages/engine-fem/src/engine_fem/study.py` (éléments finis), `apps/api` (lancement, dossier PDF, CSV, copilote), `apps/web/src/components/Analysis*.tsx`.

## 1. Principe

Une analyse part d'une version d'étude et relance **le vrai solveur** pour chaque point. Rien n'est interpolé, sauf la surface de réponse, présentée à part avec son erreur de validation croisée. Une analyse est un run comme un autre : même isolation, mêmes crédits, même historique, dossier PDF et export CSV.

L'utilisateur choisit les bornes, les écarts, les limites et la tolérance. L'interface n'en propose aucun par défaut, et le copilote ne peut utiliser que des valeurs données par l'utilisateur.

| Analyse | Méthodes | Ce qu'elle donne |
|---|---|---|
| Balayage et plan d'expériences | grille, hypercube latin, composite centré | tous les points ; surface de réponse quadratique (linéaire si les points manquent) avec R², Q² et erreur de prédiction |
| Sensibilité | un facteur à la fois ; indices de Sobol (SciPy) | effet de chaque grandeur ; part de variance directe et totale |
| Incertitudes | Monte-Carlo par hypercube latin, lois normale ou uniforme | quantiles, histogramme, probabilité de respecter une limite, corrélations de rang |
| Optimisation | évolution différentielle puis affinement local COBYQA (SciPy), sous contraintes ; un ou deux objectifs | meilleur point calculé, ou front de Pareto ; reprise en nouvelle version |
| Convergence | trois raffinements, extrapolation de Richardson | ordre observé, erreur estimée comparée à la tolérance |
| Calage | moindres carrés bornés sur mesures CSV | valeurs, écarts types, intervalles à 95 %, corrélations |

## 2. Vérification

Les tests comparent à des solutions exactes ou connues, notamment :

- balayage : solution analytique en chaque point ;
- Sobol : indices d'un modèle linéaire ;
- incertitudes : solution log-normale ;
- optimisation : optimum contraint connu, front de Pareto connu, contraintes impossibles signalées ;
- convergence : erreur estimée comparée à l'erreur vraie ; convergence irrégulière non extrapolée ;
- éléments finis : « minimiser le temps de refroidissement sous une limite de température et de déformation », l'exemple du prompt ;
- interface : durée qui maximise B dans A → B → C, dont la valeur exacte est ln(k1/k2)/(k1 − k2) = 924,2 s.

## 3. Limites connues

- Les facteurs sont les grandeurs avec unité de l'étude. **Les dimensions d'une géométrie éléments finis ne peuvent pas encore varier** (lot 4).
- L'optimisation donne le meilleur point *calculé*, sans preuve d'optimum global.
- Une analyse est arrêtée avant le délai maximal d'un run (60 s, ou 600 s pour un calcul lourd). Les calculs se suivent, sans parallélisme.
- Les incertitudes portent sur les paramètres, tirés indépendamment. L'erreur de modèle n'est pas quantifiée.
