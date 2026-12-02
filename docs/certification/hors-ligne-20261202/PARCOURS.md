# Parcours quotidiens hors connexion — liste figée le 02/12/2026

Liste fixée **avant toute mesure**. La même liste sert pour la mesure de départ et pour le bilan.

## Conditions de chaque essai

1. Téléphone neuf simulé (Chrome, 360 × 780, profil vierge, aucune donnée locale).
2. L'agent se connecte **une fois** avec le réseau, reste sur l'accueil **sans ouvrir d'autre écran**, et attend la fin de la préparation des données (indicateur « Données prêtes », au plus 3 minutes).
3. Le réseau disparaît, de deux façons, et chaque parcours est joué dans les deux cas :
   - **A — mode avion** : le navigateur se sait hors ligne ;
   - **B — réseau trompeur** : le téléphone se croit connecté, mais chaque requête vers le serveur reste sans réponse.
4. L'application est **fermée puis rouverte** sans réseau avant les parcours.

## Règle de réussite

Un parcours réussit seulement si l'agent **termine la tâche** : les vraies données sont affichées (ou l'opération est enregistrée sur l'appareil et l'écran le dit clairement), et la date de la dernière synchronisation est visible.

Un écran qui s'ouvre avec une liste vide, un chargement sans fin, ou un message « hors connexion » sans données, est compté comme un **échec**.

## Parcours par rôle

### Responsable Finance (chargé financier)

| N° | Parcours |
|---|---|
| RF1 | Ouvrir l'accueil : cartes et graphique du recouvrement affichés |
| RF2 | Suivi financier, **première visite hors connexion** : choisir une classe autorisée et voir les élèves en ordre, partiellement en ordre ou en retard |
| RF3 | Suivi financier : changer de mois |
| RF4 | Suivi financier : changer de frais |
| RF5 | Suivi financier : changer de devise (FC ↔ USD) |
| RF6 | Voir la date de la dernière synchronisation |
| RF7 | « Qui n'a pas payé ? » : choisir frais, mois et classe, puis Appliquer |
| RF8 | Recouvrement : voir le taux et le reste à recouvrer par mois |
| RF9 | Journée de caisse de l'école : totaux et mouvements du jour |
| RF10 | Rapports : ouvrir le rapport journalier déjà disponible |
| RF11 | Fiche d'un élève : situation financière |

### Caissier

| N° | Parcours |
|---|---|
| C1 | Ouvrir l'accueil de la caisse |
| C2 | Ouvrir sa caisse (enregistré sur l'appareil) |
| C3 | Rechercher un élève par nom ou matricule |
| C4 | Encaisser un paiement (enregistré sur l'appareil, reçu provisoire) |
| C5 | Encaisser pour une famille (panier) |
| C6 | Voir les mouvements de sa caisse et le détail d'une opération |
| C7 | Enregistrer une dépense |
| C8 | Clôturer sa caisse |
| C9 | Ouvrir la file des reçus |
| C10 | Inscrire un nouvel élève |
| C11 | « Qui n'a pas payé ? » |

### Gestionnaire

| N° | Parcours |
|---|---|
| G1 | Ouvrir l'accueil (pilotage de l'argent) |
| G2 | Journée de caisse de l'école, détail d'une entrée ou sortie |
| G3 | Recouvrement par classe |
| G4 | « Qui n'a pas payé ? » |
| G5 | Consulter les décisions financières |
| G6 | Liste des élèves et fiche d'un élève |
| G7 | Liste du personnel |
| G8 | Rapports disponibles |

### Promoteur

| N° | Parcours |
|---|---|
| P1 | Ouvrir l'accueil |
| P2 | Pilotage de l'argent |
| P3 | Journée de caisse de l'école |
| P4 | « Qui n'a pas payé ? » |
| P5 | Effectifs |
| P6 | Liste du personnel |

### Préfet des études limité au secondaire

| N° | Parcours |
|---|---|
| PR1 | Ouvrir l'accueil (secondaire seulement) |
| PR2 | Liste des élèves du secondaire |
| PR3 | Fiche d'un élève du secondaire |
| PR4 | Suivi financier d'une classe du secondaire |
| PR5 | « Qui n'a pas payé ? » limité au secondaire |
| PR6 | Effectifs du secondaire |

### Secrétariat

| N° | Parcours |
|---|---|
| S1 | Liste des élèves |
| S2 | Fiche d'un élève |
| S3 | Familles |
| S4 | Effectifs |
| S5 | Liste du personnel |

**Total : 47 parcours par condition réseau, soit 94 essais (A et B).**

## Essais transversaux (rapportés à part)

| N° | Essai |
|---|---|
| T1 | Retour du réseau après fermeture de l'application : les opérations enregistrées partent **une seule fois** |
| T2 | Conflit : une opération refusée par le serveur est montrée avec sa raison |
| T3 | Deux utilisateurs sur le même appareil : chacun ne voit que ses données |
| T4 | Téléchargement interrompu : la dernière copie reste utilisable |
| T5 | Rôle personnalisé avec les mêmes droits que la caisse : mêmes parcours que le caissier |
