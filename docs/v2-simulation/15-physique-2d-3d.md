# 15 | Physique 2D/3D : sources, lois, diffusion, champs transitoires

Module 4 du prompt, lot 3. Code : [fem.py](../../packages/engine-fem/src/engine_fem/fem.py) (solveur) et [study.py](../../packages/engine-fem/src/engine_fem/study.py) (étude).

## 1. Ce que l'étude décrit

| Physique | Équation | Coefficients |
|---|---|---|
| Chaleur | ρ cp ∂T/∂t = ∇·(k ∇T) + q | k, ρ, cp : valeurs ou lois en T |
| Diffusion d'une espèce | ∂C/∂t = ∇·(D ∇C) + r | D : valeur ou loi en C et T |
| Élasticité avec dilatation | ∇·σ = 0 | constants |

- **Sources** : q en W/m³, r en (unité de C)/s, par domaine ; valeur ou loi en T, t, x, y, z (et C pour la diffusion). Celles d'un même domaine s'ajoutent. Une valeur négative consomme.
- **Frontières de la diffusion** : concentration imposée, échange avec le milieu (h en m/s), flux entrant. Une frontière non citée est étanche.
- **Couplage chaleur et diffusion** : la chaleur est stationnaire et son champ donne T aux lois de diffusion, sans effet en retour. Sans chaleur, l'étude indique la température du milieu.
- **Lois** : mêmes expressions contrôlées que le moteur 1D (unités vérifiées, aucun code exécuté). Une loi de fiche utilisée hors de son domaine de validité donne un avertissement, jugé sur les températures atteintes dans son domaine pendant tout le calcul.

Une étude qui n'utilise pas ces champs garde exactement les mêmes données, donc la même empreinte.

## 2. Résolution

- Coefficients constants : résolution directe ; en transitoire, une seule factorisation (inchangé).
- Avec une loi : méthode de Newton amortie, à chaque pas de temps. Les dérivées des lois sont calculées par différence. Si le calcul ne converge pas, il échoue avec un message ; aucun résultat approché n'est rendu.
- Temps : Euler implicite, d'ordre 1. La capacité est prise à mi-chemin des deux instants. L'analyse « convergence en pas de temps » mesure l'erreur.
- Champs transitoires : 25 instants au plus, moins sur un gros maillage (300 000 valeurs au total). La carte finale garde sa précision ; les instants intermédiaires ont 6 chiffres.

## 3. Vérification

[test_physics.py](../../packages/engine-fem/tests/test_physics.py) compare à des solutions exactes :

| Cas | Référence |
|---|---|
| Source uniforme dans une plaque | parabole exacte |
| k(T) linéaire, sans source | transformée de Kirchhoff |
| k = 1 + u et source en x, y | solution manufacturée ; ordres 2 (P1) et 3 (P2) observés |
| cp(T), pièce isolée chauffée | bilan d'énergie exact |
| Source exponentielle (Frank-Kamenetskii) | température sous le seuil ; échec annoncé au-delà de δ = 0,878 |
| Réaction d'ordre 1 dans un cylindre | fonctions de Bessel, facteur d'efficacité |
| D(C, T) et réaction d'ordre 2, transitoire | moteur 1D indépendant (volumes finis), écart sous 0,5 % |
| D(T) dans un champ de température | profil logarithmique exact |

Deux études de départ s'ouvrent dans l'interface : un barreau en inox 304L chauffé dans la masse et un grain de catalyseur. Leurs dimensions et conditions sont illustratives.

## 4. Limites connues

- Une seule espèce, sans équilibre de partage entre domaines (le moteur 1D sait le faire).
- Pas de chaleur transitoire couplée à la diffusion, ni de chaleur de réaction calculée depuis C.
- La mécanique garde des propriétés constantes : une loi de dilatation de la base y est refusée.
- Une réaction rapide sur un maillage grossier peut donner des concentrations légèrement négatives ; un avertissement le signale sous −1 % du maximum.
- Ni rayonnement, ni changement de phase, ni écoulement.
- Le dossier PDF montre la carte du dernier instant seulement.
