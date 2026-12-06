# EduSync Print Connector — éditions staging et production

L’installateur est destiné à Windows x64. Il installe le lanceur, le runtime Node.js et SumatraPDF dans le profil Windows de l’utilisateur, sans élévation. Le pilote de l’imprimante doit déjà être installé.

## Deux éditions

Le même code donne deux installateurs (`build.ps1 -Edition Staging|Production`, `Staging` par défaut) :

| Édition | Installateur | Seule adresse acceptée | Dossier installé |
|---|---|---|---|
| Staging | `EduSync-Print-Setup-Staging.exe` | `https://staging.myeducsync.com` | `EduSync Print Connector Staging` |
| Production | `EduSync-Print-Setup.exe` | `https://app.myeducsync.com` | `EduSync Print Connector` |

La CI (« Print Connector Windows », aussi lançable à la main) fabrique les deux, vérifie que chacune ne connaît que son adresse et publie
les artefacts `edusync-print-setup-staging-unsigned` et `edusync-print-setup-production-unsigned` avec leur `SHA256SUMS.txt`.

Les deux éditions écoutent le même port local 47319 : sur un même poste, une seule tourne à la fois. Dans une école, installer
seulement l’édition production. Sur un poste de test qui a les deux, quitter l’une (zone de notification › **Quitter le connecteur**)
avant de lancer l’autre, et retirer son raccourci de démarrage si elle ne doit plus démarrer avec Windows.

## Construire

Sur un poste de build Windows avec Inno Setup 6, préparer la distribution Windows x64 de Node.js (`node.exe` et `LICENSE`) et la distribution portable Windows x64 de SumatraPDF (`SumatraPDF.exe` et le fichier `COPYING` de la même version). Utiliser des distributions de provenance vérifiée et conserver les versions et empreintes pour reproduire la livraison.

```powershell
.\build.ps1 -NodeDist C:\build\node -SumatraDist C:\build\sumatra -InnoCompiler 'C:\Program Files (x86)\Inno Setup 6\ISCC.exe'
```

Le build produit `dist\EduSync-Print-Setup-Staging.exe` (ou `dist\EduSync-Print-Setup.exe` avec `-Edition Production`). Pour une livraison, passer `-SignToolCommand` avec la commande Authenticode d’Inno Setup (qui doit contenir le paramètre `$f`) et vérifier la signature de l’installateur. Respecter les conditions de redistribution de SumatraPDF et fournir le code source correspondant lors de la distribution du binaire.

## Valider sur Windows

1. Fermer l’ancien agent s’il occupe le port local 47319. Installer le connecteur sur un profil Windows vierge et sélectionner l’imprimante déclarée dans Windows (par exemple `XP-80C`).
2. Sur staging (ou la production pour l’édition production), ouvrir **Documents → Logo et impression**. Si ce navigateur garde la liaison de l’ancien agent, la désactiver. Cliquer sur **Connecter mon imprimante** et confirmer dans Windows. Autoriser l’accès au réseau local si le navigateur le demande.
3. Sélectionner **Ticket thermique 80 mm**, puis imprimer un reçu existant. Vérifier sa lisibilité, le total et les bords du ticket. Tester également le refus de la demande, le redémarrage Windows, la reconnexion et l’impression classique en secours.
4. Pour arrêter le processus avant une mise à jour, utiliser **Quitter le connecteur** dans la zone de notification. L’installateur conserve la configuration du profil lors d’une mise à jour.

Chaque édition utilise uniquement son origine (staging ou production). Il écoute sur l’adresse locale, vérifie l’origine des demandes et requiert une confirmation Windows avant de transmettre la clé au navigateur. Les demandes d’impression restent authentifiées. Un envoi dont le résultat est incertain doit être vérifié avant toute réimpression.
