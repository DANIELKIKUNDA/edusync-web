# Journal des versions — EduSync

Les versions suivent la **gestion sémantique de version** ([SemVer](https://semver.org/lang/fr/)) : `MAJEUR.MINEUR.CORRECTIF`.

- **MAJEUR** (2.0.0) : changement qui oblige les écoles à changer leur façon de travailler ou leurs données.
- **MINEUR** (1.1.0) : nouvelle fonctionnalité, sans rien casser.
- **CORRECTIF** (1.0.1) : correction de défaut.
- Préversion : `-rc.1`, `-rc.2`… (candidate avant la sortie officielle).

La valeur unique se trouve dans le fichier `VERSION` ; `frontend/package.json` et `backend/pyproject.toml` portent la même
(le test `backend/tests/test_release_version.py` le vérifie). Publier une version : mettre à jour ces trois valeurs et ce
journal, puis fusionner : depuis la 1.1.1, la CI de `main` publie les images Docker sous ce numéro et pose elle-même
l'étiquette Git `vX.Y.Z` (une étiquette posée à la main doit toujours être égale à `VERSION`). Les utilisateurs voient « Version X.Y.Z » ; le code du commit reste visible
seulement comme « compilation » pour le support.

**Règle depuis la 1.1.0 (propriétaire, 06/12/2026)** : toute pull request qui change le code fait avancer `VERSION`
(au moins le CORRECTIF) et ajoute son entrée ici ; la CI la refuse sinon.

## [1.72.0] — 2027-01-02

### Ajouté

- **SMS avec ACTOR Hub** (Kinshasa) : EduSync peut envoyer ses SMS par ACTOR Hub (0,039 $ par segment en RDC, Vodacom, Orange et
  Airtel), à côté d'Orange. Il suffit de régler `EDUSYNC_SMS_PROVIDER=actorhub`, la clé et le nom d'expéditeur (voir
  `SMS_ACTORHUB_INTEGRATION.md`). Rien ne change pour les écoles : même Centre de communication, même portefeuille SMS, même
  interrupteur SMS par école.
- Un nouvel essai après une coupure n'envoie jamais deux fois le même SMS : chaque envoi porte sa clé d'idempotence.
- Les accusés de réception d'ACTOR Hub arrivent par un webhook signé (HMAC-SHA256, horodatage de moins de 5 minutes).
- Une clé de test (`ahk_test_…`) est refusée en démonstration et en production : elle n'envoie aucun SMS et ne doit jamais
  consommer les crédits d'une école.
- **SMS avec D7 Networks** : un troisième fournisseur, où l'on crée soi-même son jeton d'API dans le portail D7
  (0,038 $ par SMS en envoi local vers les quatre opérateurs de la RDC, nom d'expéditeur enregistré auprès de D7). Il
  suffit de régler `EDUSYNC_SMS_PROVIDER=d7`, le jeton et le nom d'expéditeur (voir `SMS_D7_INTEGRATION.md`). Ses accusés
  de réception arrivent sur une adresse secrète, comme pour Orange, car D7 ne signe pas ses accusés.
- **SMS avec Twilio** : compte et identifiants immédiats dans la console Twilio, nom d'expéditeur EDUSYNC sans
  enregistrement préalable pour la RDC (0,2994 $ par segment). Il suffit de régler `EDUSYNC_SMS_PROVIDER=twilio`,
  l'Account SID, l'Auth Token et le nom d'expéditeur (voir `SMS_TWILIO_INTEGRATION.md`). Ses accusés de réception sont
  signés et vérifiés avant d'être lus.

## [1.71.0] - 2027-01-02

### Ajouté
- **EduSync suit lui-même son argent** : la facture d'abonnement est créée seule, 7 jours avant chaque nouvelle période, une seule fois par période, au prix de l'offre. Jamais pour une école sans abonnement, un renouvellement manuel ou une période commencée depuis plus de 31 jours.
- **Rappels automatiques et polis** à ceux qui lisent « Mon abonnement » (boîte de réception, téléphone, e-mail) : facture prête, 3 jours avant, le jour même, puis 3, 7, 15 et 30 jours de retard. Chacun une fois, entre 8 h et 18 h. Aucun module n'est fermé.
- **Managers** : avertis, avec le téléphone de l'école, quand une facture est en retard ou quand personne dans l'école n'est joignable. L'onglet « Factures » dit combien de messages l'école a reçus.

### Corrigé
- **Cotes** : quand la session se renouvelait pendant la saisie, la fiche revenait seule à la période du jour et la cote suivante partait dans cette période. Elle reste maintenant sur la période choisie.
- **Saisie** : pour la même raison, ce qui était tapé et pas encore enregistré pouvait s'effacer dans onze autres écrans (E13, critères de délibération, conduite, reprise, règles d'inscription et de paiement, mois facturés, documents, droits de regard, parents) ; le registre d'appel revenait à la première classe.
- **Programmes** : la liste des nouveaux bulletins de l'État répond toujours. Elle échouait parfois à la première ouverture.
- **Abonnements** : une même période ne peut plus être facturée deux fois, même à la main.
- **Bulletins** : des cotes d'examen étaient cachées sous les barres du modèle de l'État dans une vingtaine de classes ; la commune chevauchait son étiquette en 7e et 8e ; les maxima généraux de la 8e étaient imprimés deux fois.
- **Lisibilité** : sur ordinateur, plus aucun texte de moins de 12 pixels.
- **Recouvrement** : sur un ordinateur portable, le suivi mensuel montre le reste et le taux sans faire glisser le tableau.

## [1.70.1] - 2027-01-02

### Corrigé
- **Notifications** : la même personne peut les activer sur le même téléphone pour la plateforme et pour chacune de ses écoles. Avant, le deuxième espace était refusé. Un téléphone qui passe à une autre personne ne sonne toujours plus pour l'ancienne.
- **Notifications** : le petit logo EduSync s'affiche sur Android, et les messages partent en priorité haute pour réveiller un téléphone dont l'application est fermée.
- **Notifications** : un refus dit maintenant quoi faire.
- **Surveillance** : la liste « Tous les domaines » montre enfin les situations annoncées par le compteur. Elle restait vide.
- **Enseignants** : deux cours du même nom se distinguent sur l'accueil et dans les rappels, par exemple « Expression Orale (Français) ».
- **Bulletins** : une classe dont le programme n'a aucun cours reçoit une explication, pas une erreur.
- **Calendrier** : le dernier mois ne dépasse plus du cadre.
- **Questions** : le bouton « Demander » ne bouge plus pendant que les exemples arrivent. Un appui rapide pouvait tomber à côté.

## [1.70.0] - 2027-01-02

### Ajouté
- **Questions sur le recouvrement** : « Quel est le taux de recouvrement de septembre ? », pour l'école, une classe ou un frais. La réponse donne l'argent payé, l'argent attendu, les élèves en ordre et les classes en retard.
- **Questions sur les élèves** : l'âge (« Quels élèves de la 8e ont 13 ans ? », « moins de 10 ans », « entre 10 et 12 ans », « âge moyen »), le sexe, l'option, les noms d'une classe. On peut croiser : « Combien de filles n'ont pas payé septembre ? ». Les élèves sans date de naissance sont signalés.
- **Questions sur les frais en tranches** : « Combien d'élèves n'ont pas payé la première tranche des frais de l'État ? ».
- **Questions sur plusieurs écoles** : dans l'espace d'une organisation et sur la plateforme. « Combien d'écoles de Lubumbashi organisent la mécanique auto ? », « Combien d'élèves ont moins de 10 ans ? », « Quelle école a le plus d'abandons ? ». Aucun nom d'élève, et l'argent seulement si l'organisation a le droit de le voir.
- **Imprimer la réponse** : la liste complète sort en PDF.
- Ces questions de l'école marchent aussi sans Internet, avec la date des chiffres.
- **Site public** : le vrai bulletin officiel rempli par EduSync, avec une élève inventée, et des exemples de questions.

### Corrigé
- « était » n'est plus lu comme le frais « État ».

## [1.69.0] — 2027-01-01

- « Demandez à EduSync » donne aussi les **chiffres sans internet** : impayés, élèves en ordre, compte et mois d’un élève, argent entré et dépensé, effectifs, classes, départs, absences, personnel, stocks, « Fais le point », étapes de mise en service. Il lit les copies des écrans gardées sur l’appareil, avec les droits de la personne, et dit toujours leur heure ou leur jour.
- La même question est comprise pareil avec et sans internet : les mots viennent du serveur, et chaque phrase du cahier d’entraînement est vérifiée des deux côtés. Les réponses sont vérifiées mot pour mot sur les mêmes chiffres.
- Ce que l’appareil ne garde pas n’est jamais deviné : « Il faut Internet pour cette question » (inscrits d’un mois passé, autres périodes d’absences…).
- L’appareil garde aussi la liste des impayés par mois dans l’autre monnaie.
- Corrigé : « combien est entré en dollars » dans un mois sans aucun dollar arrêtait le serveur ; la réponse est maintenant 0 USD.

## [1.68.0] — 2027-01-01

### Ajouté

- **« Demander l'autorisation » depuis l'appareil** (propriétaire, 01/01/2027 : « il n'y a pas une action qu'on peut
  effectuer pour demander »). Une caissière dont l'appareil n'est pas encore autorisé touche le bouton dans
  Synchronisation : l'administrateur et le gestionnaire (qui autorisent les appareils) reçoivent l'alerte « Demande
  d'autorisation d'un appareil », avec son nom et l'appareil ; l'alerte ouvre Synchronisation. Une demande par jour et par
  appareil ; l'avis dit ensuite « Demande envoyée aujourd'hui à … » et rappelle que les encaissements continuent.
  Commande `ask_device_authorization` (utilisateur et école pris de la session), route
  `POST /sync/installations/{id}/ask-authorization`.

## [1.67.0] — 2027-01-01

Robot hors connexion sur **28 comptes** (finance, pédagogie, administration, intendance, discipline, portail parents,
plateforme, quatre écoles fictives), avec des détails plus fins : recherche tapée sans réseau, puces de filtre, fiche de
la première carte d'une liste, dix filtres et huit choix par liste. Puis les deux caissiers rejoués.

### Corrigé — argent

- **Encaissement avec excédent sans internet** : le paiement et son excédent étaient bien gardés sur l'appareil, mais
  l'écran lisait un reçu qui n'existe pas encore, affichait « Connexion interrompue : l'opération n'a pas pu être
  confirmée. Réessayez » et laissait la même sélection, avec le risque d'encaisser deux fois. Il dit maintenant
  « paiement gardé, dont l'excédent en fonds anticipé », vide la sélection et propose le reçu provisoire ; le mois payé
  est aussi soldé sur l'appareil. Vérifié au retour du réseau : un seul paiement et le fonds anticipé exact au serveur.
- Deux caissiers hors connexion sur le même frais : un seul paiement au serveur, le second refusé « Déjà soldé » et gardé
  « à vérifier » (robot 8/8).
- Plans anticipés d'un élève sans internet : message clair (« ils se suivent avec le réseau ; l'encaissement marche »)
  au lieu de « donnée pas disponible ».

### Ajouté — gardé sur l'appareil

- Pédagogie : les fiches de cotes de chaque cours de l'enseignant ; la conduite pour la discipline et les titulaires ;
  Présences (élèves à suivre, jours d'école, registre du mois et du mois précédent).
- Palmarès et tableau d'honneur imprimables sans internet (copie faite par le serveur, identique).
- Suivi des frais : une recherche tapée sans internet cherche dans la liste gardée (si elle est complète ; les totaux
  d'une recherche restent ceux du serveur).
- Plateforme : puces (écoles actives, suspendues… ; utilisateurs plateforme ou écoles ; équipe active, en attente…) et
  recherches dans les listes gardées complètes.
- Portail parents côté école : Rappels, « Ce qu'ils voient », la page de chaque classe. « Mon abonnement ».
- Surveillance : les dix domaines. Journal de l'établissement : chaque domaine.
- L'appareil ne demande plus ce que le rôle n'a pas le droit de lire (moins de refus 403 sur la connexion de l'école).

## [1.66.0] — 2027-01-01

- Mise en service : quatre étapes de plus comptent dans le pourcentage, « À vérifier », sans rien bloquer : arrivée en cours d’année, conditions d’inscription, règles d’encaissement, compte du caissier. Une école à 100 % peut donc redescendre tant qu’elle ne les a pas vérifiées.
- « Demandez à EduSync » explique « Comment… ? » sans internet, avec les mêmes leçons que le serveur. Un chiffre demande toujours internet.
- Quand aucune leçon ne correspond, cinq au plus sont proposées, les plus proches d’abord.
- Corrigé : les lignes d’une réponse se chevauchaient quand leur explication était longue.
- Essais : deux contrôles dépendaient de la date et tombaient en rouge au changement d’année (fiche d’un élève dans l’organisation, registre du mois).

## [1.65.0] — 2026-12-31

### Ajouté

- **Portail parents prêt sans internet** (propriétaire, 31/12/2026 : « nous sommes en brousse ») : dès que le téléphone du
  parent a internet, il garde, sans attendre que le parent les ouvre, chaque enfant, chaque partie que l'école a ouverte
  (nouvelles, devoirs, paiements, résultats, présences, conduite), les lettres, le bulletin et les cinq derniers reçus.
  Une fois toutes les dix minutes au plus, l'une après l'autre.
- **Documents dessinés par l'appareil sans internet**, avec les colonnes et les mots du document du serveur :
  « Excel (sans numéro) » des rapports périodiques, la fiche de stock (PDF et Excel), le registre du personnel (PDF et
  Excel). Chacun n'est dessiné que si la liste gardée est complète ; sinon l'écran le dit. Les montants sont recopiés tels
  que le serveur les a écrits (FC et USD jamais additionnés).
- **La plateforme prête sans internet** : comme l'école, elle prépare en arrière-plan le premier écran de chaque module
  de son menu (écoles, organisations, utilisateurs, équipe, abonnements, notifications système, journal d'audit, état du
  service, messagerie) et leurs filtres habituels, aux adresses mêmes des écrans.
- Les listes du personnel et du stock portent l'en-tête imprimé de l'école (nom, adresse, contacts, devise), pour que
  les documents dessinés par l'appareil aient le même en-tête que ceux du serveur. Après la déconnexion d'un parent,
  une préparation encore en cours ne garde plus rien sur son téléphone.
- **Le logo de l'école sans internet** (Documents › Logo et impression, École & identité) : gardé sur l'appareil avec
  les autres copies, effacé avec elles.

### Corrigé (robot hors connexion, nuit du 31/12)

- Pédagogie › Palmarès : chaque période du filtre « Résultats de » répond sans internet, pas seulement l'année.
- Bulletins du titulaire : les changements de bulletin de ses classes sont gardés.
- Rapports périodiques : les périodes « Hebdomadaire » et « Mensuel » sont gardées, en plus du jour.
- Communication : le centre s'ouvre sans internet (état et historique gardés). Paramètres : le référentiel est gardé.
- « Qui voit quoi » : un choix fait sans internet est dit « gardé sur l'appareil », plus « enregistré, s'applique dès
  maintenant », et l'écran ne se ferme plus.
- Argent : quand la lecture d'un filtre échoue (Recouvrement, Suivi des frais), le tableau se vide au lieu de garder les
  chiffres d'un autre filtre ou d'une autre devise sous le nouveau titre.

## [1.64.0] — 2026-12-31

### Ajouté

- **Les chiffres de l'école lisibles sans internet** (propriétaire, 31/12/2026 : « l'assistant doit trouver les données hors
  connexion ») : la porte des chiffres côté appareil (`frontend/src/offline/school_reads.ts`), même sens que celle du
  moteur de questions sur le serveur (`SchoolReads`) : argent reçu, reçu par frais, dépensé, « Qui n'a pas payé ? »,
  frais, effectifs, élèves, mise en service. Chaque réponse dit l'heure de ses chiffres.
- **L'argent des caisses jour par jour** (`GET /finance/recovery/cash-days`, droit des caisses) : l'appareil le garde et
  additionne lui-même les jours de n'importe quelle période. Construit avec le texte même des mouvements des cartes du
  pilotage : une somme de jours égale la carte au franc près (test PostgreSQL réel `cash_days_postgres_integration.py`).
  Additions au centime exact (aucun calcul en virgule flottante sur l'argent).
- **Le compte de chaque élève sans internet** (`GET /finance/reports/students/accounts`, droit du compte de l'élève) :
  les mois de tous les élèves visibles de l'année, avec leurs règlements, par le texte SQL même de la fiche
  « Compte de l'élève » (test PostgreSQL réel : la copie dit exactement ce que dit la fiche ; le périmètre s'applique).
- Aussi gardés pour l'assistant : le personnel actif par catégorie, les stocks faibles, les absences d'aujourd'hui, de la
  semaine et du mois.

## [1.63.0] — 2026-12-31

### Ajouté

- **Autoriser un appareil depuis le bureau** (décision du propriétaire, 31/12/2026 ; modèle de la gestion à distance des
  grands systèmes de caisse) : dans Synchronisation, chaque appareil qui a donné de ses nouvelles porte un bouton
  « Autoriser ». L'administrateur système ou le gestionnaire autorise le téléphone du caissier sans le prendre en main ;
  le téléphone l'apprend à son rapport suivant. Autoriser deux fois ne crée pas deux appareils. Autorisation et
  révocation sont inscrites au journal ; révoquer retire le lien de l'appareil.
- **Nouvel appareil à autoriser** : qui encaisse en espèces sans internet sur un appareil non autorisé déclenche une
  alerte, une seule fois, pour ceux qui peuvent autoriser. Sur l'appareil, le caissier lit à qui le demander.
- Le **gestionnaire** voit Synchronisation, les opérations refusées, et autorise ou révoque les appareils
  (migration `0166`, registre des capacités mis à jour ; une école qui a ajusté ses rôles garde ses choix).

### Inchangé

- Le serveur ne refuse toujours pas les opérations d'un appareil non autorisé : ce sera la dernière étape, école par école,
  après l'enregistrement des appareils.

## [1.62.0] — 2026-12-31

### Ajouté

- **Synchronisation : ce que gardent les appareils.** Chaque téléphone ou ordinateur dit à l'école, dès qu'il a du réseau,
  combien d'opérations il garde sans internet, depuis quand, et lesquelles le serveur a refusées avec leur raison.
  L'onglet montre « Ce que gardent les appareils » (membre, appareil, état : à jour, en attente, sans nouvelles, refus à régler)
  et les **opérations refusées** de toute l'école : un refus ne reste plus caché sur le téléphone du caissier.
  Un refus réglé sur l'appareil (réessayé ou retiré) quitte la liste tout seul.

### Corrigé

- Sans internet, l'en-tête ne dit plus « Tout est synchronisé » : il dit l'heure des dernières nouvelles du serveur.
- « En attente d'envoi » compte les opérations des appareils ; les envois internes du serveur ont leur propre liste.
- « Caisse hors connexion » lit le vrai réglage de l'école (qui a le droit d'encaisser en espèces sans internet).
- « Autoriser cet appareil » n'ajoute plus un appareil à chaque clic ; le texte ne promet plus un blocage que le serveur ne fait pas.

### Technique

- Migration `0166_sync_device_reports` (deux tables, isolation par école, rollback fourni) ; command `report_device`,
  queries `installations` et `refusals` ; aucune écriture dans `api`. Test PostgreSQL réel `sync_devices_postgres_integration.py`.

## [1.61.0] — 2026-12-31

### Corrigé

- **Sans internet, les filtres ne demandent plus le réseau** (robot hors connexion, école fictive, 1 284 essais en mode avion) :
  - Finance : la **devise** FC ↔ USD dans tous les onglets (suivi mensuel, registres, synthèses, « Qui n'a pas payé ? », suivi des frais) ;
    le **type de frais** des synthèses par section et école ; « Classe » et « Situation » du suivi des frais ; les onglets
    « Plans détectés », « Prises en charge prévues », « Crédits & trop-perçus » et « Analyses de gestion ».
  - Surveillance : chaque **état** et chaque **domaine**.
  - Paramètres : Inscriptions, Avantages, Encaissement, Plans anticipés, Documents & signature, Qui voit quoi, Sauvegardes,
    toutes les pages des tarifs ; Documents : « Mes documents » et « Logo et impression ».
  - Pédagogie : le **Palmarès**, les changements de modèle de bulletin, « Voir » d'un programme ; le portail parents côté école.
  - Plateforme : les écrans déjà ouverts restent lisibles (400 copies au lieu de 40 ; écoles, organisations, abonnements).
- Mesuré avant/après sur le compte gestionnaire : Finance 18 manques → 0 ; administrateur (Paramètres, Documents,
  Surveillance) 13 → 3. Les données restent filtrées par le serveur selon les droits de chacun.

## [1.60.0] — 2026-12-31

- Plateforme, « Moteur de questions » : l’équipe reçoit les questions non comprises, sans nom d’école, de personne ni d’élève, et apprend au moteur ce qu’elles veulent dire. Toutes les écoles en profitent aussitôt ; chaque leçon peut être essayée avant, puis retirée.
- Une leçon qui changerait une réponse déjà juste est refusée.
- Sous chaque réponse : « Cette réponse est-elle juste ? ». Un « Non » prévient l’équipe.
- Le cahier d’entraînement passe à plus de 1 000 phrases, avec les abréviations du téléphone (« cb », « nbr », « 7 eme »).
- Corrigé : « total à recouvrer » donnait les élèves en ordre ; « les frais scolaires » était pris pour un nom d’élève.

## [1.59.0] — 2026-12-31

- « Posez votre question » s’ouvre avec un bouton flottant « Demander », le même sur tous les écrans. L’accueil est libéré. Sur téléphone, quand l’écran a sa barre d’action (« Encaisser »), le bouton se range en haut pour ne cacher aucun montant.
- Le moteur comprend beaucoup plus de façons de parler : 480 phrases dans son cahier d’entraînement, vérifiées à chaque version.
- Quand un mot l’arrête, il propose les questions les plus proches (« Vouliez-vous demander ceci ? ») au lieu de seulement refuser.
- Nouvelles réponses : les élèves inscrits pendant un mois, une semaine ou un jour, et l’effectif à la fin d’un mois.
- Corrigé : « la 7e a combien d’élèves » donnait seulement la 7e A.

## [1.58.0] — 2026-12-31

- « Posez votre question » guide une école de l’année scolaire jusqu’au premier paiement : quatorze leçons de mise en service, avec ce qu’il faut avant et pourquoi. La suite est proposée après chaque leçon.
- « Qu’est-ce qui reste à faire pour mon école ? » donne les mêmes étapes que « Mise en service », et la leçon de chacune.
- « M’y emmener » ouvre directement la bonne partie des paramètres.
- La leçon sur l’écran garde le bouton entouré visible quand une page s’ouvre.

## [1.57.0] — 2026-12-31

### Ajouté

- Moteur de questions, **l’analyste** : l’argent encaissé et dépensé est comparé à la période d’avant, sur la même durée, et réparti par type de
  frais. « Quelle classe doit le plus ? », « Qui doit le plus ? », « Par où commencer », « le mois passé », « la semaine passée », « Fais le point ».
  Chiffres du personnel en service et des stocks à réapprovisionner.
- **L’assistant** : « Et en 7e ? », « Et le mois passé ? » continuent la question d’avant ; des questions sont proposées pour continuer ; la liste de
  ceux qui n’ont pas payé se télécharge depuis la réponse.
- **L’enseignant** : « Apprends-moi » donne les leçons du travail de chacun, selon ses droits. La leçon se fait sur le vrai écran : le bouton à
  toucher s’allume, la personne le touche, l’étape suivante arrive.

## [1.56.0] — 2026-12-30

### Ajouté

- **Posez votre question** : sur l'accueil, chacun écrit sa question avec ses mots (« qui n'a pas payé septembre ? »), même avec des fautes.
  Le chiffre vient du calcul de l'écran correspondant, un bouton ouvre cet écran, et la correction lue est montrée.
- Impayés, élèves en ordre, situation d'un élève, argent encaissé, dépenses, effectifs, classes, départs, présences.
- L'étoile en haut de **chaque écran** ouvre la même question ; la réponse ouvre l'écran, ou la fiche de l'élève.
- « Combien de mois Kasongo a déjà payé ? » : mois par mois, payé, en partie, à payer maintenant, avec le reste.
- **Chaque droit devient une question** : « où sont les stocks ? », « ouvre les bulletins », « comment ajouter un agent ? » mènent à l'écran, selon les droits de la personne. Un droit ajouté sans sa question est refusé par les tests.
- « Comment… ? » : les étapes, avec le nom exact des boutons, pour qui a le droit.
- Un mot inconnu, une classe hors du périmètre ou un droit manquant : c'est dit, et aucun chiffre n'est donné. Sans intelligence artificielle ; aucune donnée ne sort.

## [1.55.1] — 2026-12-30

### Modifié
- La Pédagogie va d'office à ceux qui en ont le métier : préfet, directeur des études, directeur de discipline, directeurs du
  primaire et de la maternelle, enseignants. Le promoteur et l'administrateur ne la voient plus d'office ; une école qui le
  souhaite la leur ouvre dans « Accès & rôles ». Les choix déjà faits par une école restent.
- Le directeur du primaire ou de la maternelle prépare lui-même ses classes, son calendrier et les jours d'école.
- Une école qui a la Pédagogie voit à l'accueil s'il manque encore le compte du préfet ou d'un directeur.

### Corrigé
- Sur téléphone, les cartes de « Effectifs & dépôts » se rangent deux par deux.

## [1.55.0] — 2026-12-29

### Ajouté
- Le site public est prêt à être mis en ligne sur myeducsync.com : image à part, sans lien avec les données des écoles.
- « Créer mon école » ouvre maintenant le vrai formulaire. La formule touchée sur le site y est déjà choisie.
- Une page simple quand l'adresse n'existe pas.

### Sécurité
- Le site n'accepte aucun script extérieur et reste caché des moteurs de recherche tant que le formulaire mène à l'essai.

## [1.54.0] — 2026-12-29

Le téléphone du parent sonne, et le reçu s'ouvre d'un seul toucher.

### Ajouté
- **Parent** : toucher « Paiement reçu par l'école » ouvre le reçu. Chaque paiement de la liste a aussi son bouton « Voir le reçu » ; le reçu déjà ouvert se relit sans Internet. Il porte « COPIE DU PARENT ». Un reçu annulé ne s'ouvre plus.
- **Parent** : toucher une absence ouvre les présences, toucher des résultats ouvre les résultats du bon enfant.
- **Parent** : « M'avertir sur ce téléphone » est proposé en haut de l'accueil, avec « Plus tard » (une semaine). Sur iPhone, ou si le téléphone bloque les notifications, « Moi » explique quoi faire.

### Corrigé
- Les alertes des parents (paiement, communiqué, invitation, absence, résultats) partent en priorité haute, avec vibration, même téléphone en veille. Un communiqué est annoncé « Communiqué de l'école ».
- **Communication** : « Notification push » vers les familles n'arrivait à personne. Le message arrive maintenant dans EduSync Parents et le téléphone sonne. Avant l'envoi, l'école voit combien de parents seront atteints.

## [1.53.0] — 2026-12-29

- **Une demande d'école refusée est annoncée à la personne** : elle reçoit un e-mail poli, avec le motif et le moyen de nous joindre. Si
  l'e-mail n'est pas disponible, EduSync le dit au manager, qui appelle.
- **Une personne qui a déjà un compte** reçoit aussi un e-mail quand sa nouvelle école est ouverte.
- **Les téléphones du personnel sonnent vraiment.** EduSync annulait toutes les alertes de téléphone d'une école tant que son interrupteur
  « Communication externe » était éteint, son état de départ. Cet interrupteur ne ferme plus que les messages aux familles ; l'école garde
  un interrupteur « Notifications » pour les alertes du personnel.
- **EduSync propose l'alerte à l'accueil**, une touche suffit ; « Plus tard » la repousse d'une semaine.
- Un fait grave de conduite, un rappel de cotes et un message interne font maintenant sonner le téléphone, en plus de la cloche.
- « Demande envoyée » se termine par un bouton « Terminer », et permet de demander une autre école.
- Les e-mails des demandes d'école sont signés « L'équipe EduSync » et non plus « Votre école ».

## [1.52.0] — 2026-12-29

- **30 jours d'essai gratuit** : une école acceptée depuis « Créer mon école » reçoit ses 30 jours. Elle voit à l'accueil et dans
  « Mon abonnement » les jours qui restent, sa formule et le prix d'après. Les écoles ouvertes avant n'ont pas d'essai : rien ne change.
- Plateforme, Abonnements, onglet « Essais » : quelles écoles sont en essai, jusqu'à quand, et un bouton pour les appeler. Un avis
  signale celles à qui il reste 7 jours ou moins.
- **Un abonnement en retard ne ferme plus aucun module** : la fermeture automatique est éteinte (`EDUSYNC_SUBSCRIPTION_BLOCKING`) tant que le
  propriétaire ne la décide pas. Migration 0163.
- **Alerte sur le téléphone du manager système à chaque demande d'école** : il sonne tout de suite, même EduSync fermé, et l'alerte ouvre
  les demandes. À activer une fois par appareil, dans Écoles, « Demandes ».

## [1.51.0] — 2026-12-29

- **Créer mon école** (demande du propriétaire) : à l'adresse `/creer-mon-ecole`, une école demande elle-même son espace, en trois
  petites étapes, sans compte. Rien n'est créé avant la décision de la plateforme.
- Plateforme, Écoles, « Demandes » : appeler la personne, accepter ou refuser avec un motif. Accepter crée l'école avec sa formule et
  donne son accès à la personne (lien par e-mail, ou mot de passe provisoire si l'e-mail n'est pas branché).
- Les gestionnaires de la plateforme sont prévenus dans EduSync et par e-mail. Migration 0162.

## [1.50.0] — 2026-12-28

- **Page publique d'EduSync** (dossier `site/`, prévue pour `myeducsync.com`) : présentation, formules, groupes d'écoles et demande
  de création d'une école. Elle est séparée de l'application et n'est pas encore publiée.
- **Tous les modules construits sont en vente** (demande du propriétaire) : la console n'écrit plus « pas encore en vente » pour la
  pédagogie. Aucune école ne gagne ni ne perd un module.
- Accueil de la caisse : la mention « Solde théorique » sans montant est retirée ; le solde est le grand chiffre de la carte.

## [1.49.0] — 2026-12-28

Trois demandes du propriétaire : le bulletin et les devoirs sur le téléphone du parent, et la nouvelle année préparée en un geste.

- **Le bulletin officiel s'ouvre dans l'application du parent**, avec les seules périodes proclamées et la même règle que les
  résultats (libre, ou mois passés payés). Il se garde sur le téléphone et se relit sans internet.
- **Devoirs à la maison** : l'enseignant choisit le cours, écrit le devoir et le jour, même sans internet ; le parent le lit sur son
  accueil, « Pour demain » en premier. L'école peut fermer cette partie. Migration 0160, additive.
- **Préparer la nouvelle année** : un bouton reprend les classes, prix, réductions, conditions d'inscription, programmes et règles de
  délibération de l'année d'avant, et la règle de l'élève qui arrive en cours d'année. Deux questions, les prix et cette règle (les
  mêmes, ou à revoir) ; puis la liste de ce qui reste à faire.
- **Corrigé : le mois de la rentrée**. Quand l'année commence le 7 septembre, « Appliquer les tarifs » oubliait septembre, dû le 1er.
  Une école dans ce cas verra ce mois apparaître la prochaine fois qu'elle applique ses tarifs.
- **Corrigé : « Pas d'Internet » chez le parent**, affiché à chaque ouverture jusqu'à la réponse du serveur ; il ne se montre plus que
  si la connexion manque vraiment.
- **Corrigé : aperçu des PDF sur téléphone**, qui pouvait rester vide (fichier envoyé avec un mauvais type par le serveur web).

## [1.48.1] — 2026-12-28

- **« Se reconnecter » n'insiste plus** : une fois la pastille affichée, un réseau qui hésite ne relance plus de demandes au serveur.
  La session se revérifie au réveil de l'appareil, au vrai retour du réseau ou au clic. Défaut trouvé par un test intermittent.

## [1.48.0] — 2026-12-28

Les formules de vente (demande du propriétaire) : Finance, Pédagogie, les deux, chacune avec le portail parents, ou le système complet.

- **Le portail parents se choisit dès la création de l'école**, à côté de Finance et Pédagogie ; il ne s'achète jamais seul.
- **La fiche de l'école montre sa formule** (« Finance + Portail parents », « Système complet »…), lue dans ses modules.
- Aucun prix, aucun abonnement et aucun blocage ; les écoles en service ne changent pas.

## [1.47.0] — 2026-12-28

« EduSync doit toujours s'ouvrir » (mission du propriétaire) : avec un réseau faible, coupé ou un serveur muet.

- **Ouverture immédiate** sur ce que l'appareil connaît ; la vérification se fait derrière, sans aucun message. Les bandeaux
  « Vérification de votre session… », « Impossible de vérifier votre session » et « Votre session a expiré » disparaissent.
- **Hors connexion pendant 30 jours** (avant : 24 h pour la plateforme, 7 jours pour une école).
- **Retour à la connexion seulement si le serveur confirme un retrait** (mot de passe changé, compte désactivé, droits modifiés,
  école suspendue, déconnexion), avec une phrase claire. Un cookie perdu ne déconnecte plus : une petite pastille
  « Se reconnecter » apparaît et rien de ce qui attend d'être envoyé n'est effacé.
- `/auth/refresh` et `/auth/contexts` disent la raison d'un refus ; les raisons sont comptées dans « État du service »
  (« Reconnexions demandées »), sans nom ni secret. Aucun contrôle d'accès n'est allégé.
- **Mise à jour complète ou rien** : la nouvelle version ne remplace l'ancienne que lorsque tous ses fichiers sont sur l'appareil ;
  un téléchargement coupé reprend plus tard. « Nouvelle version disponible » n'est plus annoncé avant.
- L'écran « EduSync ne parvient pas à démarrer » disparaît. À la toute première ouverture sans réseau : « Encore un instant… »,
  puis EduSync s'ouvre seul au retour de la connexion.
- **L'espace organisation s'ouvre aussi sans internet** (il ne s'ouvrait pas du tout). Tableaux, écoles et listes de classe sont
  préparés en arrière-plan, même les onglets jamais ouverts ; la fiche d'un élève est gardée une fois ouverte. Un sujet fermé par
  la politique est effacé de l'appareil.
- **Hors connexion : une seule ligne, adaptée à la personne**, au lieu d'un grand cadre identique pour tous (« Vos cotes et
  appels sont gardés et partiront seuls. », « Vos paiements et inscriptions… »).
- Si une autre personne se reconnecte sur le même appareil, elle reçoit des écrans neufs, jamais ceux laissés ouverts.
- Appareil qui ne connaît personne : l'écran de connexion s'affiche après 4 secondes ; l'espace s'ouvre seul si le serveur confirme.

## [1.46.0] — 2026-12-28

### Ajouté
- Équipe plateforme : « Envoyer un lien de mot de passe » sur la fiche d’un membre qui a déjà activé son compte. Il choisit lui-même son mot de passe ; son code à 6 chiffres reste demandé.

### Corrigé
- « Mot de passe oublié » avec un compte de la plateforme : EduSync n’envoyait rien et ne le disait pas. La personne reçoit maintenant un mail qui explique qu’un Manager Système doit lui envoyer le lien.
- Après plusieurs mauvais mots de passe, un nouveau mot de passe débloque tout de suite la connexion, sans attendre 15 minutes.

## [1.45.0] — 2026-12-27

### Ajouté
- Organisations : « Suivi des écoles ». Pour chaque école, ce qui reste à finir dans EduSync : appels des derniers jours de classe, résultats à proclamer, titulaires, numéros des familles, dates de naissance, niveaux des classes. Une école en congé ne doit aucun appel ; une période n’est demandée que dix jours après sa fin.
- Organisations : les élèves en danger, comptés par école (beaucoup d’absences et un échec à la dernière proclamation). Jamais un nom à ce niveau ; un jour renvoyé pour les frais ne compte pas.
- Organisations : « Rapport du mois », une feuille à imprimer pour une réunion. Chacun n’y trouve que ce que son organisation lui ouvre.

## [1.44.0] — 2026-12-27

- **Organisation › D’une année à l’autre** : les élèves inscrits de cette année à côté de ceux de l’an passé, par école, par section et par niveau. L’école qui a perdu le plus d’élèves vient en premier ; une baisse de 10 % et d’au moins 10 élèves est signalée.
- **Élèves pas revenus** : ceux qui étaient là jusqu’à la fin de l’an passé, qui avaient une classe suivante dans l’école et qui n’y sont pas inscrits cette année. Celui qui a fini la dernière classe de l’école n’est pas compté comme perdu. Les nouveaux élèves sont comptés aussi.
- **Abandons** : ceux de l’an passé s’arrêtent au même jour de l’année scolaire, pour comparer deux choses pareilles. **Réussite** : la même période, proclamée les deux années.
- Une école qui n’a qu’une année dans EduSync est nommée, jamais comptée à zéro. Une feuille à imprimer reprend tout ; aucun nom d’élève.

## [1.43.0] — 2026-12-27

- **Un décès n’est plus compté comme un abandon** : sur la fiche de l’élève, le bouton « Noter un décès » demande seulement la date. EduSync ne demande ni ne garde la cause.
- L’élève n’est plus appelé, les mois suivants ne sont plus dus et la famille ne reçoit plus de rappel pour lui. Il ne peut pas être réinscrit ; une erreur se corrige avec « Réintégrer ».
- Le mot juste partout : effectifs, présences, cotes, palmarès, proclamation, recouvrement, organisation. La ligne ou la colonne « Décès » apparaît seulement quand il y en a un, et le taux d’abandon n’en tient pas compte.

## [1.42.0] — 2026-12-27

- **Organisation › Présences** : les absences, les retards, les absences sans motif et les appels pas faits, mois par mois, par école, par section, par niveau et par classe ; l’école avec le plus d’absences vient en premier. Une feuille à imprimer reprend tout.
- Seuls les jours de classe et les appels faits sont comptés, comme dans le rapport de l’école. Une école où personne n’a fait l’appel est nommée, jamais comptée comme sans absence. Aucun nom d’élève.

## [1.41.0] — 2026-12-27

- **Organisation › Résultats** : le taux de réussite de toutes les écoles, une section à la fois, comparées sur la même période ; par école, par niveau et par option, avec le détail de chaque école et de ses classes.
- **Les meilleurs élèves de toutes les écoles**, par section et par option, avec leur école et leur classe — seulement si l’organisation peut voir les noms des élèves.
- Mêmes calculs que le palmarès de l’école : seuls les résultats proclamés comptent, et une école qui n’a rien proclamé est nommée, jamais comptée à zéro. Une feuille à imprimer reprend tout.

## [1.40.0] — 2026-12-27

- **Pédagogie › Palmarès** : un palmarès par section (maternelle, primaire, secondaire), comme une école à part, pour la fin de l'année et pour chaque période, examen, trimestre ou semestre.
- **Palmarès imprimé** : en-tête de l'État et de l'école, synthèse filles / garçons, synthèse par classe, meilleurs élèves, puis chaque classe avec tous ses élèves : ceux qui ont réussi, réussi après le repêchage, échoué, les non classés avec leur motif, les abandons ; signature du titulaire et de la direction.
- **Meilleurs élèves** : par section, par option et par classe ; tableau d'honneur à afficher, où aucun élève en échec n'est nommé. À pourcentage égal, la même place.
- En fin d'année, la décision du conseil de classe passe avant le pourcentage. Seuls les résultats proclamés comptent ; une classe pas encore proclamée est nommée.
- La maternelle n'a ni points ni place : son palmarès porte les enfants qui ont terminé l'année et se prépare pendant le dernier mois.

## [1.39.0] — 2026-12-27

- **Alertes de l’organisation** : chaque matin, EduSync compare les écoles entre elles et signale ce qui sort de l’ordinaire : abandons, baisse des effectifs, classe très chargée, école silencieuse, appels non faits, absences, résultats loin derrière au même niveau et à la même période, paiements trop bas ou qui ralentissent, reçus annulés, caisse restée ouverte.
- Un problème est dit une fois, puis seulement s’il s’aggrave ; quand il est réglé, c’est dit aussi. Chaque alerte donne l’école, le chiffre, la comparaison et ouvre l’école.
- **Sur le téléphone** : tout de suite quand c’est urgent, un résumé le lundi matin pour le reste. L’écran verrouillé ne montre jamais un nom d’école ni un montant.
- Une coordination et les écoles publiques ne reçoivent jamais rien sur l’argent. Migration 0158.

## [1.38.0] — 2026-12-27

- **Le promoteur privé suit l’argent de ses écoles** : reçu aujourd’hui, cette semaine, ce mois et depuis la rentrée ; ce qui est déjà à payer, ce qui est payé et ce qui est en retard ; par école (celle qui encaisse le moins vient en premier), par section et par classe. Francs et dollars ne sont jamais additionnés. Alerte de paiement propre à l’organisation. Impression en PDF.
- Ce sont les montants de l’écran « Pilotage » de chaque école. Une coordination et les écoles publiques ne voient toujours aucun montant : le serveur refuse.
- **Entrer dans une école, en lecture seule** : une classe s’ouvre sur ses élèves, on cherche un élève par son nom, et sa fiche montre ses paiements, ses résultats proclamés, ses présences et sa famille, chaque partie seulement si l’organisation et l’école le permettent. Un observateur ne voit jamais un nom.
- Abonnements : le total d’une facture et le contrôle d’un paiement saisi à la main sont maintenant des règles du domaine (mêmes calculs, mêmes messages).

## [1.37.0] — 2026-12-27

- **L’accueil de l’organisation parle** : nombre d’écoles, d’élèves (filles et garçons), de classes et d’abandons ; les écoles à regarder (alerte d’abandons atteinte, école sans année ou sans élèves) ; les écoles qui ont le plus d’abandons.
- **Synthèses** par section, par niveau (« toutes les 1res primaires : autant d’élèves, autant de classes »), par option et par école. Chaque total s’ouvre école par école, et chaque école s’ouvre jusqu’à ses classes. Impression en PDF.
- Mêmes chiffres que l’écran « Effectifs » de chaque école. Une école dont les chiffres manquent est nommée, jamais comptée à zéro. Une organisation qui ne voit pas les mouvements ne voit aucun chiffre d’abandon. Rien n’est modifié dans les écoles.

## [1.36.0] — 2026-12-27

- **Organisations, première partie** : la plateforme peut créer une organisation (promoteur privé, coordination ou écoles publiques) à part, puis lui rattacher des écoles déjà créées. Une école peut rester seule : rien ne change pour elle. Détachée, elle garde toutes ses données et l’organisation ne la voit plus.
- **Chaque organisation a ses réglages** : ce qu’elle voit et ses seuils d’alerte. Une coordination ou des écoles publiques ne voient jamais l’argent. La direction de l’école est prévenue et lit dans ses paramètres ce que son organisation voit d’elle.
- **Deux rôles, un seul compte** : responsable et observateur. Une personne qui travaille aussi dans une école passe de l’une à l’autre avec « Changer d’espace ». L’espace de l’organisation montre pour l’instant la liste de ses écoles ; les effectifs et l’argent arrivent avec les parties suivantes.

## [1.35.2] — 2026-12-26

- **Architecture** : le signal de vie externe et le paiement mobile de l’abonnement ne sortent plus sur Internet depuis la couche application ; ils passent par un port et un adaptateur, et les règles du paiement (facture payable, solde, numéro masqué) sont dans le domaine. Rien ne change à l’écran.
- **Correction** : la demande de paiement mobile de l’abonnement était toujours refusée (« existe déjà ou est en cours »). Ce paiement n’est pas encore activé, aucune école n’était touchée. Un essai avec une vraie base le vérifie maintenant.
- **Contrôle d’architecture plus strict** : il voit aussi les appels réseau, les requêtes SQL écrites en minuscules et les imports par chemin relatif. Ces oublis ont été trouvés avec DevDoctor.

## [1.35.1] — 2026-12-26

- **Architecture, fin du rangement** : les anciens modules (documents, intendance, abonnements, modules, visibilité, journaux, alertes, messages, liens par e-mail, deuxième étape de connexion, rôles, annonces, équipe et écoles de la plateforme, imports, inscriptions) suivent maintenant le même modèle : règles dans le domaine, orchestration dans l'application, base de données et fichiers dans les adaptateurs. Le contrôle automatique est à **zéro écart** et refuse tout retour en arrière. Rien ne change à l'écran.
- **Nouvel essai automatique** avec une vraie base : console de la plateforme, connexion en deux étapes, équipe, annonces, imports et rôles d'une école, qui n'étaient encore vérifiés par aucun essai de ce type.

## [1.35.0] — 2026-12-25

- **Communiqué à tous les parents** (portail parents) : la direction l'écrit une seule fois, pour toutes les classes ou celles qu'elle choisit. Elle voit d'abord combien de parents le recevront et relit le texte. Chaque parent le reçoit une seule fois, même avec plusieurs enfants, et l'école voit combien l'ont lu.
- **Architecture** : dans le portail parents et les présences, toutes les règles métier sont dans le domaine et les PDF dans les adaptateurs ; rien ne change à l'écran. Le contrôle automatique refuse maintenant tout fichier `application` ou `ports` qui appelle la base, le web ou un outil de dessin sans passer par un port, et tout nouveau module sans domaine.

## [1.34.0] — 2026-12-25

- **Présences, « Élèves à suivre »** : EduSync montre seul l'élève absent 2 jours de suite, celui qui a 3 absences non justifiées ou 5 retards en 30 jours, et celui qui manque un jour sur dix. Le renvoi pour frais ne compte pas.
- **Message à la famille** déjà écrit (école, faits, demande polie) : WhatsApp, SMS, ou l'application des parents si la famille y est entrée. La personne relit et envoie elle-même.
- **Famille contactée** : on note l'appel, le message ou la visite ; l'élève quitte la liste jusqu'à une nouvelle absence ou un nouveau retard. On peut le noter sans internet.
- **Le système prévient le parent tout seul** (portail parents) : en plus du paiement, du reçu annulé, de l'absence et des résultats, il signale chaque **retard**. À la 3e absence sans motif ou au 3e retard en 30 jours, le message devient plus ferme.
- **Rappels automatiques des frais** (portail parents), éteints au départ : l'école choisit le jour du premier rappel et le jour du contrôle. Trois soirs par mois au plus : le mois à payer, un rappel, puis la veille du contrôle. Seulement aux parents qui doivent encore ; les congés, les promesses, les plans de paiement et les enfants payés sur salaire sont respectés. Le rappel disparaît dès le paiement.
- La direction voit les téléphones ; le titulaire voit ses élèves et peut justifier, sans les numéros.
- **Registre du mois en PDF** : A4 paysage, mêmes chiffres que l'écran, calcul de la moyenne et place pour signer.

## [1.33.0] — 2026-12-25

- **Portail parents** (module vendu à part, activé école par école) : l'école imprime un papier par parent (code à usage unique, 30 jours) ; le parent entre avec son téléphone et ne voit que ses enfants, même dans plusieurs écoles.
- Le parent lit les paiements et les mois qui restent dus, les résultats proclamés (échecs et conseils simples), les présences et la conduite, même sans internet. L'école choisit ce qu'elle ouvre, et si les résultats attendent le paiement des mois passés.
- **Avis automatiques** au parent : chaque paiement validé, chaque reçu annulé, chaque absence sans motif connu, chaque proclamation. L'écran verrouillé ne montre ni nom ni montant.
- **L'école écrit aux parents** d'une classe ou convoque un parent (jour, heure, motif) et voit qui a lu.
- Le caissier, souvent secrétaire, peut aussi donner les codes ; chaque école peut le changer.
- Copie hors ligne : elle s'installe maintenant même quand la page est déjà chargée au démarrage.

## [1.32.0] — 2026-12-25

### Ajouté
- **Téléphone : la barre du bas suit le travail de chaque jour**, plus les modules. Titulaire : Appel, Cotes, Conduite. Enseignant
  sans classe à lui : Cotes, Conduite. Directeur de discipline : Appel, Conduite. Directeur des études : Appel, Cotes, Conduite.
  Le remplaçant voit « Appel » pendant son remplacement. Le reste est dans le menu, tâche par tâche, avec les modules.
- **Le bouton de l'argent suit le droit de chacun.** Toutes les finances : « Impayés », et « Recouvrement » si l'école a fermé cette
  liste. Accès limité (Paramètres › Qui voit quoi) : « Paiements », ses classes, les élèves qui n'ont pas payé d'abord, et seulement
  ce que l'école a ouvert. Aucun accès : pas de bouton.

### Interne
- « Qui voit quoi » est rangé en domaine, application et adaptateurs ; le contrôle d'architecture lit maintenant tous les fichiers des modules.

## [1.31.0] — 2026-12-25

### Ajouté
- **La conduite suit l'appel** (présences, étape 2) : personne ne tape rien. Un retard compte tout de suite ; une absence compte
  seulement après 3 jours d'école complets sans justification. Les points sont ceux du barème de l'école.
- **Justifiée plus tard, les points reviennent** tout seuls, tant que la période n'est pas clôturée.
- **Jamais deux fois** : un retard ou une absence déjà signalé à la main ce jour-là n'est compté qu'une fois. Un élève renvoyé pour
  les frais ne perd rien.
- À la clôture de la période, la conduite est figée pour le bulletin ; si la période est rouverte, elle suit de nouveau l'appel.
- L'écran Conduite marque « (appel) » sur ce qui vient de l'appel.

## [1.30.0] — 2026-12-25

### Ajouté
- **Changer de classe quand des frais existent déjà** : ce n'est plus bloqué. Les mois passés dans l'ancienne classe gardent
  son prix ; dès le mois du changement, l'élève paie le prix de la nouvelle classe. Rien n'est recalculé.
- **Ce qui est payé reste payé** : si la nouvelle classe coûte plus cher, la caisse demande la différence ; si elle coûte
  moins cher, le trop-payé devient une avance de la famille.
- **Frais propres à une classe** : ceux de l'ancienne classe, encore à venir et non payés, s'arrêtent ; ceux de la nouvelle
  classe arrivent. Un frais déjà payé dans une autre monnaie n'est jamais converti.
- **Barèmes appliqués plus tard** : chaque mois suit la classe où l'élève était ce mois-là.
- L'écran « Changer de classe » dit, avant de confirmer, à partir de quel mois le prix change.

### Corrigé
- **Présences** : en changeant de jour, l'écran ne montre plus, même un instant, l'appel d'un autre jour sous la nouvelle date.

## [1.29.0] — 2026-12-24

### Ajouté
- **Téléphone : « Moi » dans la barre du bas**, avec une tête de personne, à la place de « Plus ». Le compte s'ouvre au milieu de
  l'écran. Tous les modules restent dans le menu ☰ en haut à gauche, maintenant visible sur chaque page.
- **Présences, étape 1 : l'appel** (Pédagogie › Présences). Tous les élèves sont présents : on touche seulement les absents et les
  retards, puis « Appel terminé ». L'appel se fait aussi sans internet et part au retour du réseau.
- **Grandes classes** : on ne parcourt pas la liste, on cherche les absents par nom ou par numéros (« 3 12 45 ») ; « Toute la
  liste » reste disponible.
- **Qui fait l'appel** : le titulaire de la classe, le directeur de discipline ou le directeur des études au secondaire, le
  directeur de section au primaire et en maternelle ; chaque école peut ajuster.
- **Titulaire absent** : la direction confie l'appel de sa classe à un autre enseignant, pour un jour ou plusieurs.
- **Absence justifiée** (maladie, deuil, raison familiale…) : notée par le titulaire, son remplaçant ou la direction, pour un ou
  plusieurs jours, aussi sans internet ; « J » dans le registre. L'élève excusé est noté absent d'avance.
- **Jours d'école** : du lundi au vendredi ou au samedi ; un ou deux appels par jour (entrée et sortie) en maternelle et au
  primaire, au choix de l'école ; jours fériés et congés : pas d'appel ces jours-là.
- **Corriger un appel** en deux touches ; l'ancien état, le motif et l'auteur restent dans l'historique.
- **Absents et retards** du jour ou de la semaine, par classe et par nom, avec les taux et les appels pas encore faits.
- **Registre du mois** : chaque élève, chaque jour, et la moyenne de présence en nombre d'élèves : présences (élèves × jours −
  absences) ÷ jours, pour le mois et depuis la rentrée, avec le calcul affiché. Chaque mois a sa propre liste : un abandon n'est
  plus compté ce mois-là et disparaît le mois suivant ; les jours avant l'arrivée d'un nouvel élève comptent comme absences ; un élève qui
  change de classe garde ses pointages dans l'ancienne et compte tout le mois dans la nouvelle.
- **Accueil** : le titulaire voit l'appel à faire, la direction le nombre d'appels faits.

## [1.28.0] — 2026-12-23

### Ajouté
- **Le message à la famille est déjà écrit** (« Écrire », dans « Familles à contacter ») : une lettre de l'école, avec son nom en
  tête, la date, l'objet, chaque enfant avec ses mois et son montant, le total et la signature de la Direction. Une forme
  courte existe pour le SMS. Le texte change si la famille n'a pas tenu sa promesse ou si elle conteste.
- La personne relit, corrige si besoin, puis envoie elle-même depuis WhatsApp ou ses SMS. EduSync n'envoie rien seul. Qui
  lit la liste sans pouvoir noter de réponse (promoteur, responsable finance) n'a pas ce bouton.

## [1.27.0] — 2026-12-23

### Ajouté
- **« À faire aujourd'hui »** sur l'accueil : cinq choses au plus, chacune avec le bouton qui ouvre le bon écran. Le caissier :
  clôturer sa caisse, imprimer les reçus, familles à contacter. La direction : caisses restées ouvertes, contestations,
  annulations depuis la veille, classe qui paie nettement moins bien que l'école. Chacun voit seulement ce que ses droits ouvrent.
- **« Familles à contacter »** dans le Recouvrement : une ligne par famille, tous ses enfants ensemble, avec le montant, les
  mois et la raison. Frais reportés, retenue sur salaire et plan de paiement suivi : la famille est laissée tranquille.
- **La réponse de la famille** : « a promis de payer le… », « injoignable », « conteste ». Une promesse dépassée sans
  paiement fait revenir la famille en tête de liste. Une réponse ne se modifie pas et ne s'efface pas : la dernière compte.
- Nouveau droit « Noter la réponse d'une famille contactée » : caissier, gestionnaire, préfet, direction de section. Le
  promoteur et le responsable finance lisent la liste sans noter.
- La liste se lit et la réponse se note sans internet. L'agent ne touche jamais à l'argent et n'envoie rien aux parents.

## [1.26.1] — 2026-12-23

### Sécurité
- **Vite 8.3.7** (8.3.4 avant) : ferme la faille critique GHSA-p4f5-76q4-ffq7. Elle ne touche que le serveur de
  développement ouvert sur le réseau ; les écoles reçoivent des fichiers déjà fabriqués et n'étaient pas exposées.
- **parse5 8.1.1** (8.0.1 avant), outil des tests d'écran seulement : ferme la faille GHSA-wp8c-jm64-5g84.

## [1.26.0] — 2026-12-23

### Ajouté
- **Modules à la carte** : la plateforme choisit, école par école, la **Finance**, la **Pédagogie** ou les deux, à la création
  de l'école puis dans sa fiche. Un seul interrupteur « Finance » couvre la caisse, les frais, les reçus, le recouvrement et
  les rapports d'argent. Chaque changement demande un motif et un code, et reste dans l'historique.
- **École sans Finance** : le serveur retire tous les droits d'argent, quel que soit le rôle. Aucun menu, carte ou bouton
  d'argent ; l'élève s'inscrit sans frais, et c'est le **Secrétariat** qui inscrit et réinscrit (il n'y a pas de caisse) ; la Vigie, la mise en service et la délibération ne parlent plus d'argent.

### Protégé
- Toutes les écoles en service gardent la Finance : elle ne se ferme que par un retrait décidé dans la plateforme, jamais par
  une date dépassée ou un abonnement suspendu. Le retrait n'efface rien : paiements et reçus reviennent à la réactivation.
- Le dernier module d'une école ne se retire pas. Migration 0148 (deux fonctions, aucune donnée touchée).

## [1.25.33] — 2026-12-23

### Sécurité
- **pypdf 6.21.4 → 7.2.0** : une faille publiée le 23/12 (CVE-2026-150312) touche la bibliothèque qui assemble les bulletins
  et lit les PDF ; corrigée en 7.2.0. Rien ne change à l'écran : 355 tests PDF et les parcours réels des bulletins (118/118,
  39/39) passent avec la nouvelle version.

## [1.25.32] — 2026-12-22

### Ajouté
- **Le titulaire change le bulletin de sa classe** : quand le nouveau bulletin de l'État arrive, le titulaire d'une classe le
  prépare et l'applique lui-même, pas seulement la direction. Le bulletin est le même pour une classe officielle dans tout le
  pays : avec des classes parallèles (1re CG A et B), un seul titulaire le change et le changement vaut pour toutes. Un
  enseignant qui n'est titulaire d'aucune classe de ce niveau ne peut ni l'ouvrir, ni le voir, ni l'appliquer.
- **Historique des changements de bulletin** : visible aussi par le titulaire (pour ses classes) ; chaque ligne dit qui l'a
  préparé et qui l'a appliqué ou annulé.

## [1.25.31] — 2026-12-22

### Corrigé
- **Tableau de bord de la plateforme** : il répondait 500 sur le staging après la 1.25.30 (une aide déplacée vers la couche
  application était encore importée à son ancienne place, à l'intérieur de la route). Les écoles n'étaient pas touchées.
- Nouveau test permanent : tout import `edusync…`, même écrit dans une fonction, doit se résoudre.

## [1.25.30] — 2026-12-22

### Modifié
- **Plus aucun module sans couche application** (garde-fou : 0 requête SQL dans les routes, 0 dans `application`,
  0 module sans couche application). Journal de la plateforme, intendance, équipe plateforme, imports et centre de
  notifications : chaque route ne fait plus que vérifier le droit, ouvrir la transaction et traduire les refus ; le travail
  vit dans `application/commands.py` (écritures, avec audit) et `application/queries.py` (lectures). Même comportement.
- **Première couche domaine pure** (intendance) : `stewardship/domain/rules.py` porte les règles du métier sans base de
  données ni HTTP (stock jamais négatif, sens d'une correction, bien sorti du patrimoine figé, réparation ouverte/clôturée,
  inventaire validé immuable, écart toujours justifié) ; elles lèvent `shared/domain/errors.RuleViolation`, et les tests
  appellent ces règles au lieu de lire du texte.
- **Filet de l'interface** : tout refus du domaine (`RuleViolation`) ou d'un cas d'usage (`NotFound`) qu'une route ne
  traduit pas elle-même devient sa réponse métier (404 / 409 / 422, en français), jamais une erreur 500 (trouvé par le
  parcours réel « trois rôles » : sortie de stock supérieure au stock).
- Tests de contrat : `tests/_adapter_calls.py` suit aussi les règles du domaine et les fonctions d'un même fichier
  d'application ; lecture des fichiers mise en cache.

## [1.25.29] — 2026-12-22

### Modifié
- **Couche application (commandes et lectures séparées)** pour les notifications internes, la synchronisation, « qui voit
  quoi » et l'audit de l'école : les routes ne font plus que vérifier le droit, ouvrir la transaction et traduire les refus ;
  les règles (destinataire membre actif, conflit arbitré une seule fois, niveaux permis, historique visible selon le domaine
  et le périmètre) vivent dans `application/commands.py` et `application/queries.py`. Même comportement.
- `shared/application/errors.py` : `NotFound` (404) et `Refused` (409, 422, 403) levés par les cas d'usage.
- Tests de contrat : `tests/_adapter_calls.py` suit aussi route → cas d'usage → méthodes d'adaptateur qu'il appelle.

## [1.25.28] — 2026-12-22

### Modifié
- **Plus aucune requête SQL dans les routes ni dans la couche application** : alertes et supervision, audit de l'école,
  communications (envois, portefeuille SMS, retours des opérateurs), centre d'import, notifications, centre de
  notifications, journal d'audit et santé de la plateforme, modules de l'école, synchronisation et visibilité passent par
  des adaptateurs. Le garde-fou d'architecture tombe à 0 requête SQL hors des adaptateurs. Même comportement.
- Tests de contrat : l'aide `tests/_adapter_calls.py` ajoute aussi les constantes SQL qu'utilise une méthode appelée.

## [1.25.27] — 2026-12-22

### Modifié
- **Plateforme, équipe plateforme, intendance et abonnements, rangement** : console de la plateforme, tableau de bord,
  annuaires des écoles et des utilisateurs, équipe et rôles de la plateforme, intendance (stock, biens, inventaires),
  abonnements, factures, paiements et retours du paiement mobile passent par des adaptateurs. Plus aucune requête SQL
  dans les routes ni dans la couche application de ces quatre modules. Même comportement.
- Tests de contrat : une vérification sur une route (« cette route verrouille la ligne ») regarde la route et les seules
  méthodes d'adaptateur qu'elle appelle (`tests/_adapter_calls.py`), jamais l'adaptateur entier.

## [1.25.26] — 2026-12-22

### Modifié
- **Accès et identité, rangement** : rôles, membres, affectations, demandes de validation, politiques de l'école,
  connexion, sessions, mots de passe, liens de compte, double vérification de la plateforme et photos de profil passent
  par des adaptateurs. Plus aucune requête SQL dans les routes ni dans la couche application de ces deux modules.
  Même comportement.

## [1.25.25] — 2026-12-22

### Modifié
- **Pédagogie, rangement terminé** : calendrier, délibérations, proclamations, résultats, reprise des cotes, E13,
  bulletins, chargement du référentiel, assistant, relances, changement de classe et documents passent par des
  adaptateurs. Il ne reste plus aucune requête SQL dans les routes ni dans la couche application de la pédagogie.
  Même comportement.

## [1.25.24] — 2026-12-22

### Modifié
- **Pédagogie, rangement (référentiel et liens de classes)** : le référentiel national, les liens « classe de l'école →
  classe officielle » et l'acceptation des suggestions passent par un adaptateur ; la route ne contient plus de SQL.
  Même comportement.

## [1.25.23] — 2026-12-22

### Modifié
- **Pédagogie, rangement (enseignants)** : la liste des enseignants, les cours attribués, les titulaires, « mes cours » et le
  barème de conduite passent par un adaptateur ; la route ne contient plus de SQL. Même comportement.

## [1.25.22] — 2026-12-22

### Modifié
- **Pédagogie, rangement (conduite)** : le barème, les faits signalés (seul ou en groupe), leur annulation, les ajustements,
  la semaine du directeur de discipline et l'alerte d'un fait grave passent par un adaptateur ; la route ne contient plus
  de SQL. Même comportement.

## [1.25.21] — 2026-12-21

### Modifié
- **Pédagogie, rangement (cotes)** : la saisie des cotes, le collage d'une colonne, le suivi de la direction et la fiche
  des points passent par un adaptateur ; la route ne contient plus de SQL. Même comportement.

## [1.25.20] — 2026-12-21

### Modifié
- **Pédagogie, rangement (programmes)** : adoption du programme officiel, brouillons, lignes, ordre, validation et recherche
  de cours passent par un adaptateur ; la route ne contient plus de SQL. Même comportement.

## [1.25.19] — 2026-12-21

### Modifié
- **Pédagogie, rangement (nouveau bulletin de l’État)** : brouillon, lignes, conversion des cotes, programme remplacé et
  bulletins signalés par les autres écoles passent par un adaptateur ; la route ne contient plus de SQL. Même comportement.

## [1.25.18] — 2026-12-21

### Modifié
- **Documents, rangement** : modèle d’import, logo, archive des documents, historique, liens signés et en-tête des PDF
  lisent et écrivent par un seul adaptateur ; la route et les services du module n’écrivent plus de SQL. Mêmes réponses, mêmes fichiers, mêmes droits.

## [1.25.17] — 2026-12-21

### Modifié
- **Première installation, rangement** : la création du premier Manager Système est une commande (verrou d’abord, puis
  vérifications, puis création) ; les requêtes vivent dans un adaptateur. Mêmes réponses et même verrou contre deux créations simultanées.

## [1.25.16] — 2026-12-22

### Sécurité
- **Audit Python** : la faille GHSA-rr9w-vmjp-9cg9 (CVE-2026-137940, Pillow 13.0.0, publiée le 22/12/2026, sans version
  corrigée) est ignorée temporairement par le contrôle de dépendances. Elle ne touche que `ImageMath`, qu'EduSync n'appelle
  jamais ; un test le garantit et exige de retirer l'exception dès que Pillow changera de version. Toutes les autres failles
  restent bloquantes.

## [1.25.15] — 2026-12-20

### Modifié
- **Réglages, rangement** : identité imprimée (devise, code de l’école, commune, province éducationnelle), signataire des documents,
  sauvegarde, numérotation et diagnostic passent par un seul adaptateur ; la route et le service de maintenance n’écrivent plus de SQL.
  Mêmes réponses, mêmes fichiers, mêmes droits.

## [1.25.14] — 2026-12-20

### Modifié
- **Personnel, rangement** : les règles qui décident qui peut affecter ou modifier un agent (section, classe, toute l’école)
  sont écrites à part et testées seules ; les requêtes vivent dans les adaptateurs. Mêmes réponses, mêmes documents, mêmes droits.

## [1.25.13] — 2026-12-20

### Corrigé
- **Avantages « Famille nombreuse » et « Enfant d’agent »** : deux avantages accordés au même instant à une même famille (ou aux
  enfants d’un même agent) sont comptés l’un après l’autre ; la limite fixée par l’école ne peut plus être dépassée.
- **Inscription sans internet** : la raison pour laquelle une classe n’est pas disponible est toujours écrite en français clair.

### Modifié
- **Élèves, rangement** : l’inscription, les dossiers en attente, les avantages et le registre ont chacun leurs règles, leurs
  commandes et leurs lectures ; les requêtes vivent dans les adaptateurs. Mêmes réponses, mêmes documents, mêmes droits.

## [1.25.12] — 2026-12-20

### Corrigé
- **Modèle de rapport avec un code déjà pris** : un message clair le dit, au lieu d’une erreur technique.
- **Aperçu d’un rapport, « Qui n’a pas payé ? » et lettre de la semaine** : le jour est celui de Lubumbashi, aussi entre
  minuit et 2 h du matin.

### Modifié
- **Rapports financiers, recouvrement et suivi par frais, rangement** : les règles, les commandes et les lectures ont chacune
  leur place ; les requêtes vivent dans les adaptateurs. Mêmes chiffres, mêmes documents, mêmes droits.

## [1.25.11] — 2026-12-20

### Corrigé
- **Deux décisions au même instant pour le même élève** : la seconde se calcule sur ce que la première a laissé.
- **Décision groupée enregistrée deux fois au même instant** : aucune décision en double.
- **Périmètre** : un agent limité à une section ou à une classe ne peut plus créer, annuler ou recalculer une décision, ni
  fixer une prise en charge, pour un élève hors de son périmètre (il ne voyait déjà pas ces élèves dans la liste).

### Modifié
- **Décisions financières, fin du rangement** : décisions, décision groupée et prises en charge ont leurs règles et commandes ;
  les registres ont leurs lectures. La situation d’un élève se lit en un nombre fixe de requêtes. Mêmes montants.

## [1.25.10] — 2026-12-20

### Corrigé
- **Report d’un frais et plan de paiement** : deux enregistrements envoyés au même instant, ou un motif fait seulement
  d’espaces, donnent un refus clair au lieu d’une erreur technique.

### Modifié
- **Décisions financières, première tranche du rangement** : report d’un frais d’inscription, plan de paiement d’un élève et
  annulation d’une ligne de reprise ont leurs règles, commandes et lectures. Mêmes règles, mêmes montants ; aucun écran ne change.

## [1.25.9] — 2026-12-20

### Corrigé
- **Deux clôtures de la journée de l’école envoyées au même instant** : la deuxième attend et répond avec le résumé de la
  journée déjà clôturée, au lieu d’une erreur technique.

### Modifié
- **Huitième et dernière tranche du rangement de la caisse** : dépenses, annulations et remboursements, correction de l’élève
  d’un paiement, clôture, réouverture et rapport de la journée. L’entrée de la caisse ne contient plus aucune requête.
  Mêmes montants, mêmes refus, même historique ; aucun écran ne change.

## [1.25.8] — 2026-12-20

### Corrigé
- **Deux ouvertures de caisse envoyées au même instant** : la deuxième répond « Votre caisse est déjà ouverte » au lieu d’une
  erreur technique. Une date mal écrite dans l’historique des caisses est aussi refusée avec un message clair.

### Modifié
- **Septième tranche du rangement : ouvrir, clôturer et consulter une caisse.** L’historique lit les montants de toutes les
  caisses de la page en une fois, au lieu de quatre lectures par caisse. Mêmes montants, mêmes refus ; aucun écran ne change.

## [1.25.7] — 2026-12-20

### Modifié
- **Sixième tranche du rangement de la caisse : l’action conseillée au caissier et les réglages d’impression.** L’entrée du
  module « Encaissement » ne contient plus aucune requête à la base. Mêmes conseils, mêmes réglages ; aucun écran ne change.

## [1.25.6] — 2026-12-20

### Modifié
- **Préparer la caisse sans internet est environ trois fois plus rapide.** Le solde était lu élève par élève ; il est lu pour
  toute l’école en une fois. Mesuré pour 500 élèves fictifs : 4504 requêtes et 6,5 secondes avant, 13 requêtes et 2 secondes après.
- **Cinquième tranche du rangement de la caisse : recherche, solde, enfants d’une famille, dettes antérieures.** Ce sont des
  lectures séparées des commandes. Mêmes montants, mêmes règles ; aucun écran ne change.

## [1.25.5] — 2026-12-20

### Corrigé
- **Une vente d’article renvoyée avec un autre élève, un autre article ou une autre quantité est refusée.** Avant, la caisse
  rendait le reçu de la première vente sans prévenir. L’écran n’envoie pas cette demande : il change de clé à chaque changement.

### Modifié
- **Quatrième tranche du rangement de la caisse : les ventes d’articles.** Mêmes prix, mêmes reçus, même stock.

## [1.25.4] — 2026-12-20

### Modifié
- **Troisième tranche du rangement de la caisse : les reçus.** Lire un reçu (PDF, panier, file d’impression) et changer son
  état (envoyé, imprimé, échec) sont maintenant deux parties séparées. Mêmes reçus, mêmes refus, même journal.

## [1.25.3] — 2026-12-20

### Corrigé
- **Le même frais envoyé deux fois dans un encaissement est refusé.** Avant, la caisse pouvait accepter plus d’argent que les
  frais ne pouvaient en recevoir. Les écrans d’EduSync n’envoient pas cette demande ; la règle protège la caisse elle-même.

### Modifié
- **Deuxième tranche du rangement de la caisse** : « encaisser » et « encaisser le panier famille » deviennent des commandes,
  leurs règles sont dans le domaine. Mêmes montants, mêmes refus, mêmes reçus.

## [1.25.2] — 2026-12-20

### Modifié
- **Caisse, « encaisser et garder le surplus en fonds anticipé »** : le code est rangé (règles, action, base de données
  séparées). Rien ne change pour le caissier : mêmes montants, mêmes refus, mêmes reçus, même journal.

## [1.25.1] — 2026-12-20

### Corrigé
- **Le tableau de bord financier et le « Recouvrement du mois » s’ouvrent plus vite**, surtout quand beaucoup de personnes
  travaillent en même temps ou quand l’école a des retenues sur salaire. Les chiffres sont les mêmes, au franc près.
- Le serveur garde ses connexions à la base ouvertes au lieu d’en rouvrir à chaque affluence.

## [1.25.0] — 2026-12-20

### Ajouté
- **Bulletins de 4e des humanités : le cadre « Examen d’État » se remplit.** Quand les points E13 sont appliqués, il montre
  les points de l’élève, le maximum général et le pourcentage. Le titulaire (ou la direction) tape le **code du centre une
  seule fois** : il s’imprime sur le bulletin de chaque élève de la classe, même saisi sans réseau.
- **Le cadre « Examen d’État » est le même sur les 30 bulletins de 4e**, d’après la photo de la 4e scientifique : mêmes cases, mêmes mots,
  même ordre. Les erreurs d’impression de l’État ne paraissent plus (« Examen de repêchage » en coupe et couture).

### Modifié
- La ligne « L’élève ne pourra passer … examen de repêchage en » n’est plus jamais barrée.

### Corrigé
- **Fiche de cotes : une cote tapée pendant qu’une autre période se charge ne part plus dans l’ancienne période.** Les cotes se cachent
  jusqu’à l’arrivée de la période demandée ; une cote tapée juste avant est d’abord enregistrée dans sa période.
- Aucun bulletin de 4e ne parle plus de repêchage (coupe et couture, latin-mathématiques, scientifique).
- Sur un petit téléphone, la page des bulletins de 4e ne dépasse plus à droite.

## [1.24.1] — 2026-12-20

### Modifié
- **Fiche élève : toutes les actions sont de nouveau des boutons visibles.** « Changer de classe », « Transfert »,
  « Suspendre » et « Déclarer abandon » (en rouge) sont à côté de « Modifier » et « Fiche PDF ». Le menu « Changer la
  situation » disparaît. Sur téléphone, les boutons se rangent deux par ligne.
- La confirmation nomme l’action et l’élève (« Transférer l’élève », « Suspendre l’élève »…) au lieu de « Confirmer l’opération ».

### Corrigé
- **Saisie « une cote à la fois » :** une touche tapée à l’instant où le pavé apparaît n’est plus perdue (« 15 » pouvait
  devenir « 5 » sur un appareil lent).

## [1.24.0] — 2026-12-19

### Ajouté
- **Personnel → « Retenues du mois ».** Les enfants dont les frais sont retenus sur le salaire de leur parent sont réunis sur
  un seul écran, regroupés par agent et déjà cochés. Après la paie, le gestionnaire décoche les exceptions (ou change un
  montant), puis confirme une seule fois. Tout est enregistré ensemble, ou rien. Un bouton « Annuler » défait la
  confirmation qui vient d’être faite. Toujours hors caisse, sans reçu.
- Un mois qui n’a pas commencé ne peut pas être retenu ; juin, dû à l’inscription, n’est jamais proposé d’office.

### Corrigé
- **Documents PDF : plus de textes superposés.** Dans le suivi financier, un long matricule s’imprimait sur le nom de
  l’élève, et « Imprimé le … » sur le titre en bas de page. Les tableaux (recouvrement, caisse, rapports, personnel, élèves,
  familles, effectifs, intendance) mesurent maintenant leurs textes : la colonne s’élargit ou le texte passe à la ligne.
  Un montant avec des centimes n’est plus arrondi dans le recouvrement.
- **Élèves & inscriptions : chaque carte ouvre exactement ce qu’elle compte.** « Enfants d’agents » ouvrait tous les élèves,
  « Contacts à compléter » toutes les familles, « Nouvelles inscriptions » et « Réinscriptions » l’historique ; certains
  chiffres mélangeaient les années. Le chiffre et la liste ont maintenant une seule définition, aussi sans internet, et les
  pourcentages portent sur toute l’école (ils étaient calculés sur les 50 premiers noms).
- **Fiche d’un élève et fiche d’une famille** : au centre de l’écran, en onglets, avec des mots simples. La fiche dit ce qui
  manque et propose « Compléter » ; les montants se lisent d’un coup d’œil ; on passe de l’enfant à sa famille et retour ;
  un enfant inscrit deux années n’y figure plus deux fois.
- **Contact d’une famille** : aucun écran ne permettait de le compléter. Un petit formulaire le fait dans la fiche ; la
  famille quitte seule la liste « Contacts à compléter ».
  Le Secrétariat en a maintenant le droit, comme le Caissier (sans pouvoir renommer ni regrouper les familles).
- **Fiche d’un agent** : elle s’ouvre au centre de l’écran, au-dessus de tout, avec des textes lisibles ; plein écran sur
  téléphone. Elle se cachait sous la barre du haut. L’onglet « Enfants » est refait : à payer, déjà réglé,
  reste, et les mois déjà retenus.
- **Retenue depuis la fiche d’un agent** : sans mois coché, tous les frais de l’année étaient réglés. Il faut maintenant
  cocher au moins un mois.

## [1.23.3] — 2026-12-16

### Corrigé
- **Abandon, transfert ou changement de classe daté trop tôt : une phrase au lieu d’un message technique.** Une date
  d’effet antérieure à l’entrée de l’élève dans sa classe affichait une erreur de base de données (SQL). EduSync refuse
  maintenant avant d’écrire, avec les deux dates : « L’abandon ne peut pas être daté du 14/09/2026 : l’élève est inscrit
  dans sa classe depuis le … ».
- **Plus jamais de texte technique à l’écran (revue de tout le système).** Le serveur traduit tout refus de la base de
  données (date ou valeur incohérente, élément déjà existant, élément lié introuvable) et tout texte écrit par le programme
  (erreurs Python, identifiants internes comme « 'class_id' », dates ou nombres illisibles) en une phrase simple, quel que
  soit le module. L’écran garde le même filet en dernier rempart, et 17 endroits (accès, invitations, décisions,
  messagerie, imprimante de reçus, graphique du recouvrement, espaces, inventaire) qui montraient le texte brut d’une
  erreur passent désormais par ce filet. Un test bloque le retour de ces affichages bruts.

## [1.23.2] — 2026-12-15

### Corrigé
- **Tout le système suit la devise de l’école.** Après les écrans de la finance, le reste partait encore en FC :
  la carte « Suivi par frais » et la carte des encaissements de l’accueil, le briefing de l’accueil, les copies préparées
  pour le travail sans réseau (Recouvrement, registres, synthèses, « Qui n’a pas payé ? », suivi des frais), la liste des
  caisses passées, les fiches de frais d’un élève ou d’une famille, et les assistants qui créent les frais. Ils partent
  désormais de la devise de l’école ; l’autre devise reste affichée quand elle existe.

## [1.23.1] — 2026-12-15

### Corrigé
- **La devise de l’école restait FC après la mise à jour.** À chaque ouverture ou rechargement de la page, la session est
  renouvelée et l’école renvoyée remplaçait celle de la connexion, sans sa devise. Le renouvellement renvoie maintenant la
  devise de l’école lui aussi : une école en dollars voit USD d’emblée, sans avoir à se reconnecter.

## [1.23.0] — 2026-12-15

### Ajouté
- **La devise de l’école.** À la connexion, EduSync donne la devise de l’école : celle de son minerval (sinon FC). Tous les
  écrans d’argent s’ouvrent dans cette devise au lieu de toujours FC : Recouvrement, Suivi financier, suivi des frais,
  rapports, contrôles de caisse, fonds d’avance, rythmes de paiement, graphique de l’accueil, et les formulaires des
  paramètres (frais, produits, tarifs). Une école en dollars (ASDI LA BONNE SEMENCE) voit donc USD d’emblée ; le choix FC
  reste possible. Effacer les filtres revient à la devise de l’école. Une session déjà ouverte la reçoit à la prochaine connexion.

## [1.22.0] — 2026-12-15

### Ajouté
- **Recouvrement : un droit par onglet.** `finance.recovery.monthly.read` reste l’entrée du module ; cinq nouveaux droits
  ouvrent chacun un onglet : suivi mensuel, registres de classe, synthèses (classe, section, école), « Qui n’a pas payé ? »
  et « Suivi financier ». On peut donner le registre de classe à un assistant sans lui montrer les synthèses.
- Le serveur contrôle le droit de l’onglet sur chaque route concernée ; l’écran n’affiche que les onglets autorisés
  (le premier autorisé s’ouvre) et dit « Aucun onglet du recouvrement ne vous est attribué. » s’il n’y en a aucun.

### Compatibilité
- La migration `0145_recovery_tab_capabilities` donne les cinq droits à **tous** les rôles (standards et personnalisés)
  qui avaient déjà `finance.recovery.monthly.read` : personne ne perd un accès. Les droits sont cochables séparément dans
  les rôles personnalisés (groupe « Vues & recouvrement »).

## [1.21.1] — 2026-12-13

### Corrigé — disque du serveur de staging (alerte Coolify « high disk usage 81 % » du 12/12/2026)
- Le déploiement du staging téléchargeait 3 images EduSync à chaque fusion et n'en effaçait jamais aucune. Après chaque
  déploiement **réussi**, le contrôleur retire maintenant les anciennes images EduSync, **une par une, par leur
  référence exacte** (`ghcr.io/danielkikunda/edusync-…@sha256:…`) : la version en service et la précédente (retour en
  arrière) sont toujours gardées ; une image encore utilisée est refusée par Docker (jamais forcé). Jamais de
  `docker prune`, jamais les images d'infrastructure, de Coolify, d'AtelierPro ou d'un autre projet. Un échec du
  nettoyage est seulement noté au journal. Aucun nettoyage après un déploiement en échec.
- Tests : le faux hôte Docker n'accepte que `image rm <une image EduSync par digest>` ; 2 nouveaux scénarios.
- À appliquer par l'administrateur : réinstaller le contrôleur (CICD.md §3, §12).

## [1.21.0] — 2026-12-13

### Ajouté — Pédagogie (V2) : historique « Changements de bulletin » (propriétaire, 13/12/2026)
- Dans « Bulletins », la direction voit tous les changements de bulletin de l'année : la classe officielle, la date,
  « Appliqué », « Annulé » ou « En cours », le nombre de changements et de cotes converties. D'un toucher : ce qui a
  changé, cours par cours. Rien n'apparaît tant que l'école n'a rien changé.
- Les deux dernières adresses du serveur qui n'avaient pas d'écran (liste et détail des changements) sont utilisées.
- Robot : après « Appliquer » puis après « Abandonner », le préfet retrouve le changement dans l'historique.

## [1.20.0] — 2026-12-13

### Changé — Pédagogie « niveau zéro », rôle par rôle (relecture des photos du robot, propriétaire 13/12/2026)
- **Aucune version du référentiel n'est plus montrée** (« Référentiel MINEDUC 2024-2025 » retiré de l'en-tête, du titre des
  PDF de bulletins) ; l'en-tête dit simplement ce que fait le rôle.
- **« Mes classes » de l'enseignant** : chaque classe est fermée et dit ce qui reste (« 3 à finir » / « Tout est donné ») ;
  on la touche pour voir ses cours ; chaque cours dit « 3 à donner » ou « fini ». La petite coche mal placée est retirée.
- **Chacun ne voit que son travail** : « Programmes » et « Options officielles » (ex-« Référentiel ») sont réservés à la
  direction ; l'enseignant garde Mes classes, Bulletins, Calendrier, Conduite ; le directeur de discipline arrive sur la
  Conduite. Chaque rôle arrive sur son onglet principal, placé en premier.
- **Bulletins (direction)** : chaque classe dit son état pour la période en cours (« P2 · 5 cours à finir » ou « Prêt »).
- La barre d'onglets montre qu'il en reste à droite (bord adouci) et garde l'onglet choisi visible.
- Robot photo : chaque onglet de Pédagogie, rôle par rôle (à la demande).

## [1.19.1] — 2026-12-13

### Corrigé — « une cote à la fois », vu sur les captures du robot
- Le guide de la première fois : le texte des 3 conseils reste un seul paragraphe (les mots en gras ne le coupaient plus
  en colonnes) et la carte ne déborde plus de l'écran.
- Le bilan montre la moyenne sur le maximum (« 14 /30 »).
- Le robot photo va à « Mes classes » par le même chemin que le scénario 13.

## [1.19.0] — 2026-12-13

### Ajouté — module Pédagogie (V2), étape 4 : « une cote à la fois » (maquette validée le 11/12/2026)
- **Sur téléphone, la fiche de cotes s'ouvre « une cote à la fois »** : un élève par écran, son nom et sa cote en très
  grand, la barre d'avancement, « Élève 17 sur 40 ». **Le pavé d'EduSync**, plus grand que celui du téléphone : chiffres,
  « Absent », effacer, « ‹ Précédent », « Suivant › ». Une cote au-dessus du maximum est refusée sur le pavé même
  (« Au maximum 20 »). Sous la moitié : en rouge.
- Chaque cote passe par **le même enregistrement que la liste** (sans réseau : gardée sur le téléphone ; deux téléphones :
  le conflit est montré). En haut, l'état de l'envoi : « ✓ Envoyé » ou « 3 en attente ».
- **« Annuler » quelques secondes** après chaque cote, au lieu de « Êtes-vous sûr ? ».
- **Le guide de la première fois** : 3 conseils, puis plus jamais.
- **Le bilan** : moyenne, sous la moitié, absents à rattraper, élèves sans cote, cotes en attente ; puis « Continuer les
  élèves sans cote », « Revoir la liste » ou « Retour ».
- La liste reste à un toucher (« Liste ») ; sur ordinateur, la liste reste l'affichage par défaut, avec le bouton
  « Une cote à la fois ». Le robot (téléphone) joue le guide, le pavé, « Absent », « Annuler » et le bilan.

## [1.18.1] — 2026-12-13

### Corrigé — vu sur les captures du téléphone (propriétaire, 13/12/2026)
- « Paiements de mes classes » : une classe sans frais dit « Aucun frais pour le moment » au lieu de « … » sans fin ;
  les classes montrées par « Voir toutes les classes » se chargent aussi.
- Le nom du frais ne se répète plus (« Minerval — Septembre », pas « Minerval — Septembre — Minerval — Septembre »).
- « Mes classes » montre 3 classes, puis « Voir toutes mes classes ».
- Passage « captures » du robot (à la demande) : les nouveaux écrans photographiés sur téléphone, rôle par rôle.

## [1.18.0] — 2026-12-13

### Ajouté — l'accueil de chaque rôle
- **« Mes cours »** (propriétaire, 12/12/2026 : « un enseignant qui n'est pas titulaire, son tableau est totalement
  différent » ; « un préfet, un directeur peuvent aussi enseigner ») : sur l'accueil de toute personne qui a des cours,
  ce qu'il reste à saisir dans SES cours pour la période ouverte, le plus gros d'abord, et « Saisir mes cotes ». Quand
  tout est saisi : « Toutes vos cotes de la période sont saisies ». Un préfet qui enseigne voit ses deux casquettes.
- **« Conduite · 7 derniers jours »** pour le directeur de discipline (et qui gère la conduite) : faits, faits graves,
  élèves concernés, et les classes qui ont le plus de faits, dans ses sections.
- L'enseignant ne voit plus « Aucun suivi pour votre rôle » : son accueil, ce sont ses cartes.
- `GET /pedagogy/grades/mine/todo`, `GET /pedagogy/conduct/week` ; le robot (téléphone) vérifie les deux cartes.

## [1.17.0] — 2026-12-13

### Ajouté — tableau de bord du titulaire
- **Carte « Ma classe »** sur l'accueil (propriétaire, 12/12/2026 : « l'enseignant titulaire doit savoir : dans ma classe
  j'ai 49 élèves, filles, garçons, abandons ») : pour chaque classe dont il est titulaire, les élèves présents, les filles,
  les garçons, les abandons, et s'il y en a, les arrivées du mois et les transferts. Comptés avec les **mêmes règles que
  la page Effectifs**. Montrée à tout titulaire, sans aucune information d'argent (les paiements restent réglés par
  « Qui voit quoi »). `GET /classes/mine`. Vérifié sur vraie base et par le robot (téléphone).
- Icônes modernes dans une pastille de couleur : élèves, filles (♀), garçons (♂), abandons (propriétaire, 13/12/2026).

## [1.16.1] — 2026-12-13

### Corrigé — caisse
- **« Mauvais élève » accessible pour une journée passée** (propriétaire, 13/12/2026 : « pour une caisse déjà passée, c'est
  dans quel onglet ? »). La correction n'était proposée que dans la caisse ouverte du jour. Elle est maintenant dans la
  **File des reçus** (Finance) : on y retrouve n'importe quel reçu, même ancien, par le nom de l'élève ou le numéro, puis
  « Mauvais élève » ouvre la correction seule (ni annulation ni remboursement). Même date, même caisse, totaux inchangés.

## [1.16.0] — 2026-12-12

### Ajouté — caisse
- **« Mauvais élève : corriger l'élève »** (propriétaire, 12/12/2026 : une caissière avait enregistré sur un enfant 4 paiements
  d'autres élèves ; l'argent de ce jour était déjà versé à la hiérarchie). Dans la contre-opération d'un reçu, une troisième
  possibilité : le paiement passe au **bon élève** avec **sa date, son heure, sa caisse et son montant** — les totaux de cette
  journée ne changent pas d'un franc. Le registre reste en écriture seule : une contre-écriture « Réaffectation » (aucun
  argent ne sort) et un nouveau paiement pour le bon élève, nouveau reçu daté du vrai jour. Motif obligatoire, tracé.
  **La caissière corrige ses propres paiements** (par défaut), même sur une journée clôturée ; **avec le droit superviseur
  (gestionnaire), tout paiement** si l'école lui donne ce droit. Jamais d'encaissement antidaté. Nouveau droit
  `finance.payments.reassign` (caissier). Migration 0144.
- **Encaissement du jour avec les noms** : chaque paiement dit l'élève, ce qu'il règle et le montant (« KALALA Banze —
  Minerval septembre — 60 000 FC »), et « Voir tous les paiements du jour ».
- Essai sur vraie base (12 contrôles : totaux du jour inchangés, même caisse et même heure, autre caissière refusée,
  gestionnaire autorisé, double correction refusée, montant trop grand refusé, traces).
## [1.15.0] — 2026-12-12

### Ajouté — « Qui voit quoi dans mon école » (lot 1 : les règles au serveur)
- **Chaque école choisit ce que chaque public voit des paiements** (propriétaire, 12/12/2026 : « chaque école a sa propre
  politique » ; « le préfet ne doit pas voir l'argent mais suivre combien sont en ordre » ; « si l'école veut, le préfet
  voit toutes les finances »). Cinq niveaux : 0 rien · 1 en ordre (un frais et un mois, sans montant) · 2 + mois de
  retard · 3 + montants dus · 4 finance complète. Cinq publics : titulaire, enseignant, préfet / direction de section,
  directeur des études, directeur de discipline. Trois modèles prêts (Discret, Collaboratif, Transparent) + réglage fin.
- **Appliqué par le serveur** : un public réglé sous la finance complète perd les droits sur l'argent qui viennent de ses
  rôles (un préfet qui est aussi caissier garde ceux du caissier) ; un montant non ouvert ne quitte jamais le serveur.
  **Une école qui n'a rien choisi ne change pas** (écoles en service : APN, Riziki).
- `GET/PUT /settings/visibility-policy` (la personne qui gère les accès ; chaque changement tracé) ;
  `GET /finance/standing/classes` et `GET /finance/standing` : qui est en ordre dans une classe, au niveau ouvert, pour
  le titulaire (sa classe), l'enseignant (ses classes), la direction et les directeurs (leurs sections). Migration 0143.
- Essai sur vraie base (15 contrôles : chaque public, chaque niveau) et tests unitaires.
- **Écran « Qui voit quoi »** dans les Paramètres (Documents & sécurité) : un modèle en un toucher, puis un choix par public.
- **Carte « Paiements de ma classe »** sur l'accueil, seulement si l'école l'a ouverte : chaque classe avec « 32/49 en
  ordre » ; un toucher ouvre la liste (frais et mois au choix), coupée au niveau ouvert. Lecture seule.
- Le robot (téléphone) : la personne qui gère les accès choisit « Collaboratif » ; le titulaire voit qui est en ordre
  sans aucun montant ; le préfet ne voit plus « Finance » mais suit qui est en ordre dans sa section.

## [1.14.0] — 2026-12-11

### Ajouté — module Pédagogie (V2), hors ligne (étape 3, partie 3 : les documents)
- **Les documents s'impriment sans réseau** (option A validée) : bulletins officiels de la classe, listes de proclamation,
  fiche E13, fiche des points. Avec le réseau, le téléphone garde en arrière-plan une copie toute prête des documents de
  ses classes, fabriquée par les mêmes fonctions et avec les mêmes droits que l'impression normale (identique au pixel
  près). Sans réseau, il imprime cette copie et dit « Copie du … » : une cote donnée depuis, sans réseau, n'y est pas
  encore. Sans réseau, le bulletin d'un seul élève vient avec la copie de toute la classe.
- **Économe pour le serveur** (mesuré par le robot : tout redessiner toutes les 15 minutes le saturait) : les documents
  ne sont préparés que pour les classes dont on est titulaire ou qu'on a ouvertes ces 7 jours, au plus toutes les 2 heures
  par classe, et seulement les listes des périodes proclamées et de la dernière période finie.
- Serveur : `GET /pedagogy/documents/offline-copy` ; un essai sur vraie base (7 contrôles) ; le robot (téléphone)
  imprime bulletins et liste de proclamation le réseau coupé.

## [1.13.0] — 2026-12-11

### Ajouté — module Pédagogie (V2), hors ligne (étape 3, partie 2)
- **Les actions de fin d'année se font sans réseau** : % de repêchage, proclamer (« proclamer quand même » demandé sur le
  téléphone s'il reste des non classés), annuler une proclamation, valider ou annuler la 1re et la 2e délibération,
  appliquer ou annuler les points E13. Chaque action est gardée sur l'appareil et part au retour du réseau ; le serveur
  revérifie tout à ce moment-là et refuse un double. L'écran dit « gardé sur l'appareil » au lieu de faire comme si
  c'était déjà fait. L'ajustement de conduite reste en ligne (il compterait double).
- Le robot (téléphone) proclame le réseau coupé ; la proclamation est dans la base au retour du réseau.

## [1.12.0] — 2026-12-11

### Ajouté — module Pédagogie (V2), hors ligne (étape 3, partie 1)
- **Tous les écrans de la Pédagogie s'ouvrent sans réseau** : classes, résultats et places de chaque période finie, « Ce
  qui empêche de classer », proclamation, disponibilité du bulletin, conduite, suivi des cotes, référentiel, calendrier,
  programmes, repêchages à encoder, et l'aperçu de la délibération en fin d'année. Avec le réseau, le téléphone prépare
  ces copies en arrière-plan (une demande après l'autre, avec une pause, toutes les 15 minutes) ; sans réseau, l'écran
  les montre. Les documents (PDF) et les actions viendront dans les parties 2 et 3.
- Le robot (téléphone) coupe le réseau et ouvre les classes, les résultats et la conduite (titulaire et préfet).

## [1.11.0] — 2026-12-11

### Ajouté
- **« Changer de classe » dans la fiche d'un élève** (le serveur savait le faire, aucun écran ne le permettait) : nouvelle
  classe, date (aujourd'hui, déjà mise), motif. Les cotes des cours que la nouvelle classe enseigne aussi suivent l'élève.
- **Le robot (téléphone) joue les derniers cas** : élève arrivé après la 1re période (le titulaire donne ses cotes depuis
  « Ce qui empêche de classer ») ; changement de classe (les cotes suivent) ; primaire en fin d'année (pas de repêchage,
  un examen manqué → rattrapage proposé). 16 scénarios.

### Corrigé
- **Reçus sans réseau** (propriétaire, 11/12/2026 : « on refuse d'imprimer les reçus hors ligne ») : « Imprimer les reçus
  affichés » et « Imprimer la sélection » assemblent les copies de chaque reçu gardées sur l'appareil en un seul document ;
  « Confirmer imprimé », « Échec » et « Les classer dans Envoyés » sont gardés sur l'appareil et envoyés au retour du
  réseau (les paiements ne changent pas).
- **Fiche de cotes : « Arrivé après la période »** s'affiche sur toute période finie, pas seulement clôturée — l'enseignant
  sait pourquoi la case est vide (trouvé par le robot).

## [1.10.0] — 2026-12-11

### Ajouté — module Pédagogie (V2)
- **« Reprise en cours d'année »** (propriétaire, 11/12/2026, maquette validée) : une école qui commence EduSync après
  quelques périodes recopie ses **bulletins papier, élève par élève**, comme on lit le bulletin (cours en lignes, périodes
  passées en colonnes). L'assistant de la classe le propose de lui-même ; les périodes passées sont déjà cochées ; pavé de
  chiffres, Entrée = case suivante, sous la moitié en rouge, barre de progression, bilan puis « Voir les résultats et
  proclamer ». **Le titulaire et la direction** recopient tous les cours, **seulement les périodes déjà finies et
  seulement les cases vides** (une cote donnée par un enseignant n'est jamais remplacée) ; chaque case est tracée « REPRISE ».
  Une cote **recopiée** reste corrigeable par la reprise (faute de frappe), à nouveau tracée — trouvé par le robot.
  **Sans réseau** : la page s'ouvre depuis le téléphone et chaque cote part plus tard, sans doublon. Migration 0142.
- Le robot (téléphone) joue la reprise ; un essai sur vraie base en vérifie les règles (10 contrôles).

## [1.9.3] — 2026-12-11

### Ajouté
- **Trois écrans qui manquaient** (le serveur savait déjà le faire, personne ne pouvait s'en servir) : **réimprimer la
  liste proclamée** à l'identique ; **annuler une proclamation** (direction seulement, avec un motif ; la liste reste dans
  les archives) ; **ajuster la conduite** d'un élève (directeur de discipline : gros boutons −5 / +5 et un motif).
- **Le robot bulletins joue tous les autres cas, sur téléphone** : « Abs. », colonne de cotes collée, fiche des points
  imprimée, deux téléphones sur la même case (le conflit est montré, jamais écrasé), période clôturée (seule une case
  vide se donne encore, en rattrapage), relance d'un enseignant, réouverture avec motif ; proclamation réimprimée puis
  annulée ; délibération et E13 annulés ; conduite (un fait, plusieurs élèves, fait annulé, ajustement) ; nouveau bulletin
  de l'État avec ordre changé, cours pas enseigné ici, cours retiré, cours ajouté — et un changement abandonné.

### Corrigé (trouvé par le robot sur téléphone)
- **Bulletins › une classe du primaire ne déborde plus sur le côté du téléphone** : les longs boutons « Donner : cours ·
  période » du panneau « Ce qui empêche de classer » passent à la ligne.
- **Conduite : le compteur « faits signalés » suit les élèves** (il restait à 0 après un signalement).

## [1.9.2] — 2026-12-11

### Changé
- **Robot bulletins refait avec Playwright Test, joué sur un téléphone** (propriétaire, 11/12/2026 : « à chaque niveau
  appliquer des vrais patterns » ; le module sera utilisé à 99 % sur téléphone). Une fiche par écran (connexion,
  Pédagogie, Mes classes, Bulletins, délibération, nouveau bulletin de l'État), des repères comme une personne (rôle et
  nom des boutons), une trace complète à chaque échec, un rapport lisible, Redis comme en vrai. Sur chaque écran, des
  contrôles « qualité téléphone » : rien ne déborde sur le côté, boutons assez grands pour le doigt.

## [1.9.1] — 2026-12-10

### Corrigé
- **Le « direct » ne boucle plus quand le service temps réel (Redis) est en panne** — trouvé par le robot bulletins :
  l'écran se reconnectait sans pause (184 000 fois en un passage) et noyait le serveur ; les autres pages attendaient des
  minutes. Le serveur répond maintenant « réessayez dans 30 s » et garde la connexion calme ; l'écran attend 2 s, 4 s,
  8 s… jusqu'à 30 s. Même règle pour la cloche des notifications.
- **Une page n'attend plus la copie gardée sur l'appareil** : chaque lecture attendait d'avoir rangé sa copie hors ligne
  avant de s'afficher ; si l'appareil tardait, la page restait « en chargement » alors que le serveur avait répondu. La
  copie a maintenant 1,5 s au plus, puis la réponse s'affiche (la copie se termine en arrière-plan).
- **Bulletins › une classe : choisir la période déjà affichée ne bloque plus la page** — la page effaçait ses résultats
  pour recharger la même période, et rien ne les rechargeait : elle restait « en chargement » (trouvé par le robot).

### Ajouté
- **Robot bulletins avant chaque fusion** (propriétaire, 10/12/2026 : « il faut des vrais tests réels ») : dans une base
  jetable, une école d'essai fictive avec le module Pédagogie ; un vrai navigateur se connecte comme le titulaire, tape à
  l'écran la cote qui manque, imprime les bulletins officiels et la liste de proclamation de sa classe du primaire et la
  proclame ; puis comme le préfet, qui fait de même pour la classe des humanités (« Proclamer quand même » avec un élève
  non classé). La vérification lit la base et chaque PDF : une page par élève, identité du bulletin, année en cours,
  l'élève passé de « N.C. » à classé grâce à la cote tapée.
- Le robot joue aussi **tous les cas de fin d'année**, en quatre temps comme dans une école : points **E13** de la 4e et
  fiche E13 ; **« Le bulletin de cette année est arrivé »** pour la 3e (points changés, cotes converties, bulletin
  reconstruit) ; **1re délibération** de la 2e (critères de la classe, règle financière, relèvements, un échec et un
  repêchage décidés par le conseil) ; **% de repêchage** tapés par l'enseignant ; **2e délibération**. Chaque bulletin
  est contrôlé : A4, une page par élève, identité, année en cours, MAXIMA GÉNÉRAUX en rouge ; une image de chaque bulletin
  est gardée avec le résultat.

## [1.9.0] — 2026-12-10

### Ajouté — module Pédagogie (V2), lot 4 : bulletins
Réservé aux écoles qui ont le module Pédagogie : sans lui, rien ne change (serveur et menus). Staging seulement jusqu'à
la fin de la V2.
- **Bulletins officiels de l'État** remplis pour chaque classe (primaire, 7e-8e EB, humanités), avec l'année scolaire en
  cours et la ligne MAXIMA GÉNÉRAUX en rouge ; identité du bulletin (code de l'école avec son tiret, commune, province
  éducationnelle) saisie une fois.
- **« Le bulletin de cette année est arrivé »** : la direction applique le nouveau modèle de l'État pour sa classe ; cotes
  converties, aperçu, annulation, tout tracé ; le bulletin est reconstruit dans le style de la page officielle.
- **Résultats de classe et fiche des points**, élèves non classés, abandons ; **liste de proclamation** et synthèse de la
  section ; **« Proclamer »** par le titulaire, liste gardée telle qu'elle a été lue.
- **Élèves inscrits en retard et cotes de rattrapage**, cotes qui suivent l'élève qui change de classe.
- **Assistant qui prévient** : classe prête, cotes de rattrapage, listes non proclamées.
- **Délibérations** : 1re délibération (critères de l'école, relèvement, péréquation, aperçu sans effet, validation,
  annulation), règle financière de l'école, repêchage en % par l'enseignant du cours, 2e délibération, décision sur le
  bulletin ; **points E13** de la 4e fixés par le titulaire.
- Migrations additives 0128 à 0136.

## [1.8.1] — 2026-12-10

### Corrigé
- **Synthèse par section et synthèse école : les élèves exonérés ne sont plus comptés** (propriétaire, 10/12/2026 :
  « sur le graphique on montre 396 élèves concernés et dans le tableau autre chose »). Un élève dont le frais est ramené à
  0 était compté comme concerné et « en ordre » ; il ne l'est plus, comme dans le graphique, le suivi mensuel, la synthèse
  par classe, le registre et « Qui n'a pas payé ? ». Les montants ne changent pas.
- **Suivi des frais** : un élève exonéré n'apparaît plus dans la liste ni dans « Élèves concernés », et n'est plus
  compté « en ordre » (il reste visible sur la fiche de l'élève et de la famille).
- **Analyse par type de frais** (Rapports) : la colonne « Élèves » devient « Élèves concernés », avec une colonne
  « Exonérés » à côté.
- **Même langage partout** : « Élèves concernés », « Élèves en ordre », « Élèves non en ordre » sur les écrans, les PDF,
  les Excel et le registre imprimé (à la place de « Redevables »).

## [1.8.0] — 2026-12-09

### Ajouté
- **Le responsable financier a ses PDF sans réseau** (propriétaire, 09/12/2026 : « le responsable financier doit aussi,
  comme les autres, avoir des PDF sans réseau »). Suivi mensuel, synthèses (classe, section, école) et registre de classe :
  sans réseau, l'appareil dessine le PDF (ou l'Excel) à partir de l'écran qu'il garde, avec le même en-tête de l'école, les
  mêmes colonnes et la ligne « Frais : … · Période : … ». Les écrans du recouvrement portent pour cela l'identité imprimée
  de l'école.
- **Robot PDF avant chaque fusion** (« le robot est comme une personne ») : école fictive dans une base jetable ;
  gestionnaire, responsable financier et caissier ouvrent chaque écran et cliquent chaque bouton « PDF », avec puis sans
  réseau ; chaque PDF est vérifié (A4, nom et contacts de l'école, date d'impression, « Page 1 / N », largeur).

### Corrigé
- Excel fait sans réseau : les colonnes au-delà de Z (registre de classe) ont des références valides.

## [1.7.2] — 2026-12-09

### Corrigé
- **La synthèse du recouvrement dit ce qu'elle compte** (propriétaire, 09/12/2026 : « le document … ne porte pas le type
  de frais, par conséquent il peut créer une confusion »). Sous le titre, en gras : « Frais : Minerval · Période :
  Octobre », ou « Frais : tous les frais · Période : toute l'année » quand rien n'est filtré ; la section ou la classe
  quand la synthèse en vise une. La même ligne figure dans l'Excel.
- L'adresse de l'école ne touche plus le trait sous l'en-tête des PDF.

## [1.7.1] — 2026-12-09

### Corrigé
- **Le PDF téléchargé garde son vrai nom** (propriétaire, 09/12/2026 : « pourquoi quand on télécharge le PDF son nom
  change ? on lui attribue un code ? »). Le PDF s'ouvrait dans la visionneuse d'EduSync à partir d'une adresse temporaire
  du navigateur, et « Télécharger » reprenait le code de cette adresse. Le nom donné par le serveur
  (`journal_caisse_2026-12-09.pdf`, `synthese_section_CDF.pdf`…) suit maintenant le document jusqu'au bouton
  « Télécharger » ; à défaut, le titre et la date. Sans réseau aussi (`annuaire_des_eleves.pdf`…).
- La barre propre au navigateur est masquée dans la visionneuse : son bouton de téléchargement donnait le code.
  Imprimer, Télécharger et Ouvrir séparément restent en haut de la visionneuse.
- La synthèse du recouvrement envoyait son PDF sans nom ; un test vérifie désormais que chaque PDF du serveur a un nom.

## [1.7.0] — 2026-12-08

### Ajouté
- **Identité de l'école sur tous les PDF** (propriétaire, 08/12/2026 : « pourquoi ce document ne contient pas les identités
  de l'école, comme pour le registre par classe ? »). Un seul en-tête pour tous les documents : logo, nom, adresse,
  téléphone, e-mail et devise de l'école ; un seul pied de page : école — titre, « Imprimé le … », « Page 1 / N ».
  Synthèses et suivi du recouvrement, rapport de direction, rapport de la semaine / du mois, journal et rapport de caisse,
  reçu de fonds anticipé, rapports financiers, relevé élève, personnel, intendance, listes d'élèves et de familles,
  registre des inscriptions, effectifs.
- **Sans réseau**, l'annuaire, le registre des inscriptions et le répertoire des familles portent le même en-tête et le
  même pied de page (l'identité de l'école est gardée avec la copie locale, même quand l'appareil recolle les pages
  gardées de l'annuaire et des familles).

### Corrigé
- **Mise en page A4** : les tableaux prennent toute la largeur de la page (la synthèse et les effectifs restaient
  étroits au milieu d'une page paysage, comme si elle était en A3).
- Un test vérifie chaque PDF avec des données fictives : format A4, nom et contacts de l'école, date d'impression,
  numéro de page, largeur du tableau. Robot sur le banc : 0/15 PDF conformes avant, 12/12 après (gestionnaire, en ligne).

## [1.6.3] — 2026-12-08

### Corrigé
- **Hors ligne, tous les rôles** (propriétaire, 08/12/2026 : « il faut le faire pour tous les rôles »). Un robot a ouvert sans
  réseau chaque écran et chaque onglet des 13 rôles de l'école. Avant : 15 écrans en trou (Paramètres pour 12 rôles,
  Surveillance pour les 13, Communication, Synchronisation, Journal…). Après : 8 rôles sans aucun trou.
  - Les écrans fixes (Paramètres, Surveillance, Communication, Synchronisation, Logo et impression, Journal de
    l'établissement) sont préparés sur l'appareil, chacun seulement pour les rôles qui y ont droit.
  - L'appareil garde jusqu'à 1 500 copies au lieu de 400 : un gestionnaire en faisait 466 et perdait les premières.
  - Le Journal de l'établissement garde la même adresse toute la journée (avant : une nouvelle à chaque ouverture).
  - « Accès & rôles » reste volontairement en ligne (les comptes ne sont jamais gardés sur l'appareil) et le dit clairement.

## [1.6.2] — 2026-12-08

### Corrigé
- **Recouvrement → Synthèse par classe / par section / école : PDF et Excel** affichaient « Synthèse inconnue » : le
  serveur envoyait l'export vers l'écran d'affichage. L'export arrive maintenant au bon endroit ; un test vérifie qu'aucun
  autre export de l'application n'a ce défaut.
- **Fiche élève sans réseau** (propriétaire, 08/12/2026 : « il y a toujours des données qui nécessitent le réseau »). Les fiches
  des élèves et des familles sont copiées juste après la liste des élèves, au lieu de la fin de la préparation qu'un réseau
  faible n'atteignait pas : ouvrir un élève affichait « Cette donnée n'est pas disponible hors connexion ». Si la copie n'est
  pas encore faite, la fiche s'ouvre quand même depuis la ligne de l'élève déjà sur l'appareil.

## [1.6.1] — 2026-12-08

### Corrigé
- **Caisse : le plan de la famille est le montant par défaut** (propriétaire, 08/12/2026). Quand la caissière cochait le
  mois elle-même, la caisse remplissait le montant du mois (ex. 26 000 FC) et il fallait penser à cliquer « Proposer
  69 000 FC ». Maintenant, avec un plan, le montant est toujours celui du plan, quelle que soit la façon dont le mois est
  coché ; un champ vidé compte aussi le plan. Le montant du mois reste à un clic : « Seulement avril : 26 000 FC »
  (et « Revenir au plan » pour annuler).

## [1.6.0] — 2026-12-08

### Ajouté
- **Plan de paiement : ce que la famille a déjà versé** (propriétaire, 07/12/2026, cas d'une famille qui paie 69 000 FC
  depuis septembre). Le plan a un mois de départ (« Suivi depuis ») et une case par mois depuis ce mois : aucun mois
  n'est sauté. Tout ce que la famille a versé (reprise de l'ancien système, caisse, hors caisse, retenue) remplit les
  cases dans l'ordre ; un mois passé non rempli est « en retard » et reste à payer ; le reste dû remplit les mois suivants
  (le dernier versement complète). Chaque passage vaut toujours le montant du plan : seul le DERNIER est différent ;
  un surplus est une avance qui réduit ce dernier versement, il ne coupe jamais un mois en deux. Migration `0141_finance_payment_rhythm_start.sql` (colonne ajoutée, rien n'est effacé).
- **Rythme reconnu tout seul** : quand une famille a apporté au moins deux fois le même montant, autre qu'un mois normal,
  la fiche propose « EduSync a reconnu un rythme : 69 000 FC à chaque passage » avec « Utiliser ce plan » (tout pré-rempli).
- **Finances → Décisions financières → Plans détectés** : la liste des familles de l'année qui paient déjà à leur propre
  rythme sans plan enregistré ; « Enregistrer le plan » d'un clic, ou « Tout enregistrer ». Rien n'est créé tout seul.

## [1.5.0] — 2026-12-07

### Ajouté — la caisse répartit seule le montant donné par le parent (demande du propriétaire)
- Paiement normal inchangé : le montant est pré-rempli et la caissière confirme.
- Si le parent donne plus que les mois cochés, la caisse remplit seule les mois suivants dans l'ordre (frais liés
  ensemble) ; le dernier mois rempli peut rester partiel, même quand l'école exige un acompte minimum.
- Le mois suivant s'affiche directement dans « À payer maintenant » (« Ensuite · Décembre ») avec un bouton
  « + Décembre · total … » : plus besoin d'ouvrir « À venir ».
- L'aperçu de la transaction et la fenêtre de confirmation montrent chaque mois rempli (« partiel · reste … »).
- Au-delà de tout ce qui est dû : bouton « Rendre X au parent », ou fonds anticipé si l'école l'autorise.

### Ajouté — plan de paiement d'un élève (fiche élève)
- La direction (droit « décisions financières ») fixe sur la fiche le montant que la famille apporte à chaque passage
  (ex. 69 000 FC) et, si elle veut, le mois où tout doit être soldé. Un nouveau plan termine l'ancien, rien n'est effacé ;
  chaque plan est tracé (qui, quand, pourquoi) et peut être décidé sans internet.
- À la caisse, le montant du plan est pré-rempli et réparti seul ; une ligne « Plan de la famille » le rappelle. Le dernier
  versement complète : jamais plus que le reste dû ; à partir du mois de fin, la caisse propose tout le reste.
- La caisse sans internet connaît aussi les plans (paquet hors ligne).
- Échéancier visible avant d'enregistrer (modèle Klarna / plans des universités) : chaque versement avec son mois et son
  montant. Si le montant ne suffit pas pour finir au mois choisi, EduSync le dit (« le dernier versement serait de … ») et
  propose « Répartir également : X par passage ». À la caisse : « après ce versement : reste … ».
- Migration additive `0140_finance_payment_rhythms` (table isolée par école, jamais supprimée).

### Modifié — mois étalé (plans anticipés de l'école, ex. juin réparti sur janvier → mai)
- Le moteur existait déjà (obligatoire ou facultatif, portée école/section/classe). Décisions du propriétaire ajoutées :
  le reste d'arrondi va sur la DERNIÈRE part (un montant en francs reste en francs entiers) ; un élève arrivé tard, ou
  qui a manqué une part, paie les parts manquées avec la dernière paie du plan.
- À la caisse, la part du plan s'ajoute toute seule au mois payé (plan obligatoire, ou parent qui a adhéré) : montant
  pré-rempli « mois + part », ligne « Part du plan · Mai » dans l'aperçu, la confirmation et le reçu ; un seul paiement.
  Si le parent donne davantage, la répartition normale reprend et la part manquée ira sur la dernière paie.

### Ajouté — bloc « À venir » plus intelligent
- Le mois suivant (ou la tranche suivante) s'affiche directement dès que le précédent est coché : novembre → décembre,
  1re tranche → 2e tranche, sans ouvrir « À venir ».

## [1.4.0] — 2026-12-06

### Ajouté — connecteur d'impression directe pour la production
- Le connecteur Windows existe maintenant en deux éditions tirées du même code : **staging** (inchangée) et **production**
  (`EduSync-Print-Setup.exe`), qui n'accepte que `https://app.myeducsync.com`. Le site de production l'autorisait déjà.
- La CI fabrique et essaie les deux installateurs, et vérifie que chacun ne fait confiance qu'à sa propre adresse.
- Les deux écoutent le même port local : sur un poste, une seule édition tourne à la fois (une école installe la production).

## [1.3.3] — 2026-12-06

### Modifié — registre de classe imprimé sans bloc de fin (demande du propriétaire)
- Le cadre « Synthèse de l'année » et la zone « Fait à…, Signature et cachet » sont retirés du PDF et de l'Excel :
  ils tombaient souvent seuls sur une page de plus. Les chiffres de l'année restent dans le pied du tableau
  (dernière colonne « Total »). Une classe de 6 élèves tient maintenant sur une seule page.

## [1.3.2] — 2026-12-06

### Corrigé — boutons PDF / Excel du recouvrement qui semblaient ne rien faire
- Le bouton touché affiche tout de suite « Préparation… » avec un petit cercle qui tourne ; les autres boutons attendent
  (plus de double clic qui lance deux fois le même document).
- Si le serveur ne peut pas préparer le document, un message clair s'affiche en haut de l'écran, sous les onglets.
  Avant, l'erreur était avalée en silence, ou affichée tout en bas, sous le long registre, hors de vue.
- Valable pour le registre (cette classe, la section, toute l'école), le suivi mensuel et les synthèses.

## [1.3.1] — 2026-12-06

### Corrigé — flèche « ‹ » aussi dans l'espace plateforme
- Sur téléphone, l'espace **Plateforme** affiche maintenant la flèche « ‹ » en haut à gauche, comme l'espace école :
  absente sur le tableau de bord, présente sur Écoles, Accès, Équipe, Santé, Messagerie, Campagnes, Journal…
- Depuis une fiche (école, identité, entrée du journal…), « ‹ » revient à la liste, puis au tableau de bord ; elle suit
  la même pile que le bouton retour du téléphone et ne fait jamais sortir d'EduSync.

## [1.3.0] — 2026-12-06

### Ajouté — registre financier de classe imprimable (Finances › Recouvrement › Registre des classes)
- PDF en **A4 paysage pleine largeur** (au lieu d'A3, réduit d'environ 30 % à l'impression sur A4) : marges de 5 mm,
  colonnes réparties sur 287 mm, **toutes les cases encadrées** de noir, lignes d'au moins 7,5 mm pour écrire au stylo,
  en-tête du tableau sur deux niveaux (frais, puis mois / tranche) **répété à chaque page**, « Page x / y », date
  d'impression, synthèse de l'année encadrée et zone de signature (nom et fonction du signataire de l'école).
- En-tête de l'école : logo, nom, adresse, téléphone, devise ; classe, section, année scolaire, devise monétaire.
- Pied du registre calculé **pour chaque mois et chaque frais** (élèves redevables, montant attendu, montant régularisé,
  reste à recouvrer, élèves en ordre, élèves non en ordre, taux), aligné sous sa colonne, et colonne **« Total »** :
  ce que chaque élève a régularisé sur l'année, et les chiffres de l'année. Calcul fait une seule fois par le serveur :
  l'écran, le PDF et l'Excel donnent exactement les mêmes chiffres.
- Excel imprimable tel quel : A4 paysage, une page de large et autant de pages que nécessaire (au lieu de tout tasser
  sur une page), lignes d'en-tête répétées, toutes les cases encadrées, montants « 1 250 000 », dates réelles
  JJ/MM/AAAA, logo, « Page x / y ». L'export de plusieurs classes garde cette mise en page sur chaque feuille.
- Écran : « Imprimer les registres — cette classe · la section · toute l'école », en PDF et en Excel, visible sans
  ouvrir une classe (avant : caché dans un menu replié).

### Corrigé
- « Élèves en ordre » / « Élèves non en ordre » (et non « à l'ordre »).
- Dates d'inscription au format JJ/MM/AAAA (et non AAAA-MM-JJ).
- Un élève qui abandonne en janvier n'est plus marqué « Abandon » dès septembre, et un élève transféré en décembre
  est marqué jusqu'en juin : l'impression suit la même règle que le calcul (date d'échéance de chaque frais).

## [1.2.0] — 2026-12-06

### Ajouté — bouton retour sur téléphone
- Sur téléphone, chaque écran sous l'Accueil a une flèche **‹** en haut à gauche (modèle Material 3 de Google et barre de
  navigation d'Apple) : elle ramène à l'écran précédent, exactement comme le bouton retour du téléphone (une seule pile).
  Indispensable sur iPhone, où une application installée n'a ni bouton retour ni geste de retour fiable.
- Un écran ouvert directement (notification, lien, rechargement) revient à l'Accueil au lieu de quitter EduSync.
- La barre du haut affiche le titre de la page réellement ouverte (« Tarifs & barèmes ») ; une seule flèche et un seul
  titre par écran. Le menu reste à un toucher dans « Plus ».
- La visionneuse de documents, l'aperçu d'un reçu et la saisie des cotes se ferment avec la flèche ou le retour du
  téléphone, au lieu de quitter tout le module.
- Ordinateur : inchangé (fil d'Ariane « Accueil › Module »).

## [1.1.1] — 2026-12-06

### Modifié
- La version se publie toute seule : à chaque fusion sur `main` qui fait avancer `VERSION`, la CI publie les images
  (`edusync-backend`, `edusync-frontend`, `edusync-backup`) sous ce numéro et pose l'étiquette Git `vX.Y.Z`.
  Plus d'étiquette à poser à la main.

## [1.1.0] — 2026-12-06

Première version numérotée depuis la mise en production (14/11/2026, app.myeducsync.com ; écoles APN et EXCELLENCIA
COLLEGE RIZIKI). La 1.0.0 n'a jamais été étiquetée : cette entrée reprend tout ce qui a été livré depuis la 1.0.0-rc.2.

### Ajouté — 100 % hors connexion, y compris les actions
- Toutes les fonctionnalités de l'école restent utilisables sans réseau ou quand le réseau « trompe » (4G affichée,
  serveur muet) : Élèves (historique, familles, cartes enfants d'agents et familles nombreuses), Finance, Personnel
  (fiche agent), Effectifs, sur téléphone 360 px.
- Décisions financières, reports de frais et avantages enregistrés sans réseau, **en attente de validation** par le
  serveur au retour (accepté, ou refusé avec sa raison).
- Annulation / remboursement d'un paiement et clôture de la journée de caisse **préparés** sans réseau, exécutés au
  retour ; la clôture ferme la journée où elle a été décidée. Zéro doublon, même si l'appareil renvoie deux fois.
- Seuls les comptes, rôles, mots de passe, accès et imports demandent encore le réseau.

### Ajouté — depuis la 1.0.0-rc.2
- Production sur Coolify et supervision (alertes e-mail, santé des services et de la sauvegarde).
- Reprise des écoles réelles : date d'inscription réelle à l'import, annulation d'une ligne de reprise, report de juin,
  avantages après inscription, regroupement des frères et sœurs.
- Rapports : rapport financier journalier professionnel, rapports de la semaine et du mois envoyés automatiquement par
  e-mail, rapport de recouvrement de direction par type de frais.
- Caisse et reçus : impression directe (EduSync Print Connector, ticket 80 mm), file des reçus qui diminue,
  encaissement mobile avec confirmation, plus d'encaissement dans la caisse d'un jour passé.
- « Nouvelle décision » en parcours guidé ; exonération en groupe ; décisions pour toute l'année.
- Mobile premium : Impayés, filtres « Qui n'a pas payé ? », alertes, démarrage plus rapide, bascule de rôle.
- Périmètres par section (préfet, directeurs) sur Élèves, Effectifs, Finance et Personnel.
- Module Pédagogie (V2, vendu à part, en préparation sur staging) : référentiel MINEDUC, programmes, enseignants,
  cotes, conduite, délibérations, bulletins.

### Corrigé
- Reçus, rapports, journaux de caisse et exports affichent l'**heure de Lubumbashi** (UTC+2) et non plus l'heure
  universelle (un paiement de 11 h 33 s'imprimait 09:33).
- Sessions : plus de « Session expirée » ni de « Hors connexion » à tort après une coupure.

## [1.0.0-rc.2] — 2026-11-01

### Ajouté — moteur d'exigibilité financière annuelle (PR #33)
- Par école et par année scolaire, une **politique d'exigibilité** décide, frais par frais, ce qui est réellement dû
  quand un élève arrive en cours d'année : mois antérieurs à l'inscription non exigibles, dus en entier, ou dus à un
  pourcentage choisi ; et pour le mois d'arrivée, un pourcentage selon le jour d'inscription (tranches de jours).
- La politique se prépare en brouillon (Paramètres › Tarifs), s'essaie par un **aperçu par classe**, puis s'active
  (droit `settings.tariffs.apply`) ; elle s'applique à la génération des frais, et le recouvrement distingue « non
  exigible » d'une exonération. Migration `0105_finance_annual_exigibility`.
- Certifié sur PostgreSQL réel dans la CI (`tools/ci/mef_postgres_integration.py`).

### Corrigé — mise à jour de l'application (audit)
- La nouvelle version se télécharge en arrière-plan pendant que l'on travaille ; l'avis « Nouvelle version disponible »
  n'apparaît qu'une fois ce téléchargement terminé.
- La version en cours n'est plus remplacée sous les doigts de l'utilisateur (ses modules hors ligne restent jusqu'au clic).
- « Mettre à jour » redémarre depuis l'appareil : mesuré sur réseau lent, 2,9 s au lieu de 13,8 s, avec le message
  « Installation de la mise à jour… » au lieu d'un écran sombre muet.
- L'application s'ouvre depuis l'appareil à chaque démarrage (plus d'attente du réseau pour la page).
- Un écran d'une ancienne version qui n'existe plus sur le serveur se recharge une seule fois sur la nouvelle, au lieu
  d'afficher « Connexion impossible ».

## [1.0.0-rc.1] — 2026-11-01

Première version candidate.

### Ajouté
- **Temps réel pour tous les rôles de l'école** : ce qu'un membre enregistre (encaissement, inscription, stock,
  personnel…) apparaît chez les autres en une à deux secondes, sans recharger — accueil et « Le point du jour »,
  caisses, reçus, recouvrement, panier d'encaissement (un autre caissier encaisse le même élève : les frais réglés
  disparaissent aussitôt), élèves, effectifs, intendance, personnel, communication, accès, documents. Le signal ne
  contient que le domaine changé ; chaque écran relit ses données avec les droits du membre.
- **Travail hors ligne pour tous les rôles de l'école** (et non plus seulement la caisse), opérations rejouées sans
  doublon au retour du réseau ; comptes et accès, imports, annulations et clôture de journée restent en ligne.
- **Passe « mobile d'abord »** sur l'école et la plateforme : barre du bas propre à chaque rôle (dont « Encaisser »
  pour qui encaisse), un seul titre par écran, petites cartes en blocs 2 × 2, tableaux en cartes, fenêtres en feuilles.
- Rôles créés par l'école à partir d'un rôle standard (ex. « Assistant du promoteur » depuis le Promoteur).
- Numéro de version standard affiché dans l'application (« Version 1.0.0-rc.1 ») et dans l'avis de mise à jour.
- Encaissement en mode caisse : action conseillée présélectionnée au choix de l'élève.
- Téléphone : barre d'encaissement fixe (« Encaisser 25 USD », puis « Imprimer »), panier familial depuis la même barre.
- Ordinateur : l'encaissement tient dans la fenêtre (liste qui défile dans sa colonne, panneau « Encaisser » toujours
  visible) et se fait au clavier : recherche → Entrée → Entrée ; F9 encaisser, Échap effacer, F2 rechercher.
- Famille : F4 charge les enfants ; Entrée met l'enfant au panier et ouvre le suivant avec son mois conseillé ;
  au dernier, Entrée (ou F9) encaisse le panier. Même principe sur téléphone (« Au panier », puis « Encaisser le panier »).

### Modifié
- Réseau : « Hors ligne » seulement après vérification (3 échecs sur 10 s) ; retour en ligne après 2 réponses
  d'affilée ; une coupure d'une seconde ne fait plus basculer l'application.
- Après un retour du réseau, la session est revalidée (une révocation est appliquée).

### Corrigé
- L'application installée ne se recharge plus quand on glisse l'écran vers le bas, y compris téléphone tourné.
- **Sécurité** : pypdf 6.21.2 → 6.21.4 et pyasn1 0.6.4 → 0.6.5 (11 failles publiées, détectées par l'audit de la CI).
- Une dépense de caisse rejouée après une réponse perdue n'est plus enregistrée deux fois (idempotence côté serveur).
- La mensualité exigée à l'inscription peut être encaissée avant les mois précédents ; seule elle échappe à l'ordre (PR #29).
- « Superviser les caisses » ouvre bien la Caisse (et non le Recouvrement).
