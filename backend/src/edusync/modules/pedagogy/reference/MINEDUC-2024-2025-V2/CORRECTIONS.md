# Référentiel officiel MINEDUC 2024-2025 (version V2)

## Provenance

Ces données viennent du projet père `DANIELKIKUNDA/educsunc-platform`, dossier `docs/donnees-reference/referentiel-academique` (commit `4dc18864`). Elles ont été extraites des bulletins officiels du MINEDUC 2024-2025.

| Fichier | Contenu | Nombre |
|---|---|---|
| `sections.json` | Maternelle, Primaire, Secondaire | 3 |
| `options.json` | options d'études : code officiel, sigle et groupe (GENERAL, GROUPE_1, GROUPE_2) | 51 |
| `classes.json` | classes officielles : section, option, cycle, structure d'évaluation | 215 |
| `courses.json` | cours officiels, chacun présent une seule fois | 483 |
| `programmes.json` | programmes par classe : ordre du bulletin, maxima P1 P2 EX1 P3 P4 EX2 P5 P6 EX3 | 130 programmes, 2 653 lignes |

**Structures d'évaluation**
- Primaire : trimestriel, soit P1 à P6 et EX1 à EX3.
- 7e et 8e EB, et humanités : semestriel. P5, P6 et EX3 valent toujours 0.

## Corrections du propriétaire (22/11/2026)

Règles : **« l'examen est toujours le double de la période »** ; un cours sans examen n'a aucun point d'examen, et ses périodes valent la même chose.

| Classe | Cours | Champ | Avant | Après |
|---|---|---|---|---|
| 2HYDRO | Français | EX1 | 10 | 100 |
| 2HYDRO | Mathématiques | EX1 | 10 | 100 |
| 3SC | Systématique et Jardinage | EX1, EX2 | 20 | 40 |
| 3SC | Géologie / Écologie | EX1, EX2 | 20 | 40 |
| 4HR | Pratique professionnelle (sans examen) | P3 | 200 | 100 |

27 noms étaient mal encodés dans la source (par exemple « PÃ©dagogie » au lieu de « Pédagogie ») ; ils ont été réparés.

Les intitulés de domaine utilisent désormais tous la même apostrophe. Par exemple, « L’UNIVERS SOCIAL ET ENVIRONNEMENT » s'écrivait de deux façons.

## Corrections d'après les bulletins officiels (23/11/2026, lot 4b)

Chaque programme a été comparé, ligne par ligne, à la page du **bulletin officiel MINEDUC 2024-2025** de sa classe
(cours, ordre, maxima). Règle du propriétaire : **le bulletin officiel fait foi**. Après correction, 114 pages sur 118
concordent exactement ; les 5 autres ne diffèrent que par une abréviation ou une coquille imprimée sur la page
officielle (par exemple « 10 » au lieu de « 100 » pour l'examen de Français en 2HYDRO).

**Faux cours retirés** : mots du bulletin pris pour des cours lors de l'import du projet père.

| Cours retiré | Classes | Origine |
|---|---|---|
| « Pour le contrôle » | 4FOR, 4HEB, 4HP, 4IA, 4LM, 4MMO, 4MUS, 4PN, 4PPS, 4VET | texte du cadre « Examen d'État » |
| « Obt. » et « MAX » | 4SOC | titres de colonnes |

**Cours absents de la page officielle, retirés** :

| Classe | Cours retirés |
|---|---|
| 3HYDRO | « O.d.t. », « R.d.m. » |
| 4HYDRO | « O.d.t. » |
| 3MA | « T.h.p. » |

**Cours de la page officielle qui manquaient, ajoutés à leur place** :

| Classe | Cours ajouté | Maxima |
|---|---|---|
| 1HYDRO, 2HYDRO, 3HYDRO | Travaux pratiques (sans examen) | 100 par période |
| 2NOR | Travaux pratiques (sans examen), avant le stage | 100 par période |
| 4MEN | Religion, Éducation à la vie, Éducation civique et morale | 10 par période |
| 1HP | Travaux musicale / Écriture | 20 par période |
| 4ELEC | Application électrique (avant Automation ; le mot « Application » avait été pris pour la ligne du bas) | 20 par période |
| 1TCC, 2TCC | Travaux ménagers (sans examen) | 20 par période |

Les écoles qui avaient déjà adopté ces programmes sont corrigées à la mise à jour : le faux cours est retiré s'il n'a
aucune cote, le cours manquant est ajouté, l'ordre officiel est rétabli. Une cote déjà saisie n'est jamais effacée.

Correspondance confirmée : la page « Pédagogie générale / cycle court » est celle de la **Normale** (1NOR, 2NOR).
Page de la **4e Scientifique** (4SC) : construite le 28/11/2026 d’après le bulletin de l’État 2025-2026 (voir plus bas).

## Ce qui manque dans la source

- Aucun programme pour la maternelle, 3NOR et 4NOR.
- Aucun programme pour 20 options : AD, EC, HA, TOUR, CHI, EI, IMP, COM, RT, METEO, AC, MD, PETRO, CM, MINGEO, METAL, DB, PIS, MC et GEO.

EduSync signale ces classes à l'école, sans rien inventer.

## Contrôles

Ces règles sont vérifiées à chaque chargement et par la base elle-même :
- chaque cours existe ;
- un cours n'apparaît qu'une fois par programme ;
- une classe semestrielle a P5, P6 et EX3 à 0 ;
- un cours avec examen a EX = 2 × P pour chaque période ;
- un cours sans examen a tous ses examens à 0.

## 4e Scientifique (4SC) — bulletin de l'État 2025-2026 (28/11/2026)

D'après la photo du bulletin officiel envoyée par le propriétaire. La page manquait ; elle est construite sur la page de
la 3e Scientifique, qui a exactement la même forme (19 cours dans les mêmes groupes), avec le cadre « EXAMEN D'ETAT »
à la place du repêchage, sans les lignes « passe / double », et le code IMPRIGE/P.S/016.

| Groupe | Programme |
|---|---|
| Mathématiques | Algèbre, Stat. & Analyse 30 · Géométrie 20 · **Probabilités 10** (nouveau cours, à la place de la trigonométrie — décision du propriétaire) · Dessin scientifique 10 |
| Sciences de la vie et de la terre | **Biologie générale 30** · **Écologie 20** · **Géologie / Évolution 10** (nouveau cours) |
| Sciences physiques, technologie et TIC | Chimie 30 · Physique 30 · TIC 10 |
| Langues | **Français 30** · **Anglais 30** |
| Univers social | Religion 10 · Éducation à la vie 10 · Éd. civique et morale 10 · Géographie 20 · Histoire 20 · Philosophie 20 |
| Développement personnel | Éd. physique et sportive 10 |

Maxima par période ; l'examen vaut le double. Total : 360 par période. Une école qui avait déjà adopté l'ancien
programme 4SC passe au nouveau par « Nouveau bulletin de l'État » (les cotes sont converties et tracées).

## 3e Scientifique (3SC) — nom mal imprimé

La page officielle 3SC répète la ligne « Sociologie africaine » de la 2e ; le cours au programme est l'**Esthétique** :
le nom est corrigé sur le bulletin.
