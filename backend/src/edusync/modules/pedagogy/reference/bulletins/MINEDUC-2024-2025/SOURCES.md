# Bulletins officiels MINEDUC 2024-2025 (pages vierges)

Ces fichiers sont les **bulletins officiels vierges** du Ministère (MINEDUC), repris du projet père
`DANIELKIKUNDA/educsunc-platform`, dossier `docs/assets/bulletins_sources` :

| Fichier | Source dans le projet père | Pages |
|---|---|---|
| `mineduc_2024_2025_toutes_sections.pdf` | `Bulletins MINEDUC 24-25 toutes sections par ordre alphabétique.pdf` | 106 |
| `mineduc_2024_2025_commerciale_gestion.pdf` | `bulletinsCG.pdf` | 4 |
| `mineduc_2024_2025_mecanique_generale.pdf` | `9.01_BULLETINS MECANIQUE GENERALE.pdf` | 4 |
| `mineduc_2024_2025_coupe_couture.pdf` | `Bulletindetcc.pdf` (page 1 = couverture) | 4 |

EduSync ne redessine pas le bulletin : il écrit les valeurs dans les cases de **la vraie page de la classe**. Le bulletin
d'archive est donc le bulletin officiel lui-même, rempli. L'enseignant y recopie chaque case sur le bulletin cartonné de
l'État, à la même place (décision du propriétaire du 23/11/2026).

## `layouts.json` : la carte des cases

Pour chaque page, `layouts.json` donne, en points PDF (origine en haut à gauche, `y` = ligne d'écriture) :
- les classes qui utilisent la page (1re et 2e partagent parfois une page) et la famille du modèle ;
- l'identité : province éducationnelle, ville, commune, école, élève, sexe, lieu et date de naissance, classe ;
- les cases à remplir une par une : N° ID (23 cases), CODE de l'école (9 cases), N° PERM (13 cases) ;
- les 9 colonnes (P1, P2, EX1, TOT S1, P3, P4, EX2, TOT S2, TG) ;
- une ligne par cours, dans l'ordre officiel, avec le code du cours EduSync de chaque ligne ;
- les lignes du bas : MAXIMA GÉNÉRAUX, TOTAUX, POURCENTAGE, PLACE / NBRE D'ÉLÈVES, APPLICATION, CONDUITE.

Les positions ont été **mesurées sur chaque page** : traits du tableau, libellés imprimés et chiffres des lignes MAXIMA.
Elles n'ont pas été estimées. Le test `backend/tests/test_v2_lot4b_bulletins.py` vérifie que chaque ligne officielle
correspond à un cours du programme, dans le même ordre.

## Contrôle

- 106 pages d'humanités (famille `SEM_MAXIMA`) : toutes les lignes de cours correspondent au programme EduSync, après
  les corrections décrites dans `../../MINEDUC-2024-2025-V2/CORRECTIONS.md`.
- À venir : le primaire (trimestres, domaines et sous-totaux), la 7e et la 8e EB, les humanités scientifiques
  (domaines), l'enseignement spécial.
- Page encore manquante : 4e Scientifique (4SC), annoncée par le propriétaire.
