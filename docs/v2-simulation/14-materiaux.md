# 14 | Base de matériaux

> Module 3 du prompt. Code : `packages/sim-core/src/sim_core/materials.py` (fiches, calcul, vérification), `packages/sim-core/src/sim_core/catalogue.json` (catalogue public), `apps/api/src/industria_api/materials.py` (API, fiches d'organisation), `apps/web/src/app/(app)/materiaux/` et `apps/web/src/components/MaterialPicker.tsx`.

## 1. Principe

Aucune propriété n'existe sans source. Chaque propriété porte : une valeur, une loi ou une table en température ; son unité ; son domaine de validité ; l'incertitude publiée quand il y en a une ; sa citation et son lien.

Une étude qui prend une valeur dans une fiche garde la référence `id@version/propriété (T=293.15 K)`. **Le serveur recalcule la valeur à chaque enregistrement** : une référence inventée ou une valeur modifiée est refusée, qu'elle vienne de l'interface, de l'API ou du copilote. Une valeur modifiée à la main redevient une saisie de l'utilisateur.

Une loi (`k(T)`…) garde son domaine de validité. Si la température du calcul en sort, le run porte un avertissement. Le dossier PDF cite la source d'origine de chaque propriété.

## 2. Catalogue public

31 fiches, 99 propriétés. Les coefficients sont lus dans les fichiers des sources, pas recopiés à la main.

| Source | Contenu |
|---|---|
| [NIST, propriétés cryogéniques](https://trc.nist.gov/cryogenics/materials/materialproperties.htm) | aluminium 6061, inox 304 et 316, cuivre, Ti-6Al-4V, Inconel 718, PTFE, polyamide, G-10 ; de 4 à 300 K environ |
| [NIST SRD 150](https://srdata.nist.gov/CeramicDataPortal/Pds/Scdaos) | alumine et carbure de silicium frittés, de 20 à 1500 °C |
| [ANL-75-55](https://www.osti.gov/servlets/purl/4152287) | inox 304L et 316L solides, de 300 à 1700 K |
| [MIL-HDBK-5J](http://everyspec.com/MIL-HDBK/MIL-HDBK-0001-0099/download.php?spec=MIL_HDBK_5J.139.pdf) | valeurs mécaniques et masses volumiques des alliages à l'ambiante |
| [Pátek et al., 2009](https://www.nist.gov/document/jpcrd38200921ppdf) | eau liquide à 0,1 MPa |
| [U.S. Standard Atmosphere, 1976](https://ntrs.nasa.gov/citations/19770009539) | air sec, de 200 à 320 K |
| [NIST Monograph 177](https://nvlpubs.nist.gov/nistpubs/Legacy/MONO/nistmonograph177.pdf) | masse volumique du cuivre |
| [Plastics Europe](https://plasticseurope.org/wp-content/uploads/2021/11/20130719applicability_of_mathematical_modelling_for_the_estimation_of_specific_migration_of_substances.pdf) | diffusion des migrants dans 13 polymères (borne supérieure de Piringer) |

Écarts relevés entre sources, écrits dans les fiches :

- inox 304L : le tableau 7 d'ANL-75-55 est décalé de 100 K par rapport à son équation (22). La masse volumique du même rapport confirme l'équation, retenue ici ;
- inox 316L : la dilatation d'ANL-75-55 dépasse de 20 % environ celle du NIST ; elle est laissée de côté ;
- inox 304 à l'ambiante : la conductivité d'Argonne est 15 % environ sous celle du NIST.

Pour ajouter une fiche publique : l'écrire dans `catalogue.json`, traduire ses textes dans `messages_en.py`, et ajouter à `test_materials.py` une valeur publiée. Une correction est une **nouvelle version** ; l'ancienne reste dans le fichier pour les études qui la citent.

## 3. Fiches d'une organisation

Les ingénieurs créent leurs fiches (valeur, table collée depuis un tableur, ou formule), avec une source obligatoire. Elles sont privées (RLS), versionnées et immuables. Retirer une fiche la masque ; les études qui la citent restent vérifiables.

## 4. Vérification

Les tests comparent aux valeurs publiées par les sources (tableaux d'ANL-75-55, tableau 8 de Pátek, atmosphère au niveau de la mer), vérifient que la loi et la valeur d'une fiche coïncident, et refusent les valeurs falsifiées, hors domaine, sans source ou d'une autre organisation.

## 5. Limites connues

- Une fiche décrit un matériau type. Elle ne remplace pas une mesure sur le lot utilisé.
- La diffusion dans les polymères est une **borne supérieure** (pire cas de migration), pas une diffusivité mesurée.
- En 2D/3D, la chaleur et la diffusion acceptent les lois ([15](15-physique-2d-3d.md)) ; la mécanique garde des valeurs constantes, sans avertissement si le champ s'éloigne de la température choisie.
- Masse volumique absente pour le PTFE, le polyamide et le G-10, faute de source vérifiée. Pas de liquides autres que l'eau, ni de cinétiques publiques.
- Une table de plus de 11 points donne des valeurs, mais pas de loi.
- Viscosité, énergie d'activation et constante de vitesse se consultent dans la fiche ; aucune étude ne les remplit encore automatiquement.
