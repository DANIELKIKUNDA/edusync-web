# ADR-005 — Commands, queries et read models

**Décision du propriétaire, 20/12/2026. Complète l'ADR-002 (DDD + Clean + Hexagonale, monolithe modulaire).**

## Règle pour tout nouveau code
| Élément | Où | Rôle |
|---|---|---|
| Règle métier | `modules/<module>/domain` | Aucune technique, aucun SQL |
| **Command** | `modules/<module>/application` | Tout ce qui écrit : applique le domaine, passe par un port |
| **Query** | `modules/<module>/application` | Tout ce qui lit ; n'écrit jamais |
| Port | `modules/<module>/ports` | Ce dont l'application a besoin, sans dire comment |
| Adaptateur | `edusync/adapters` | Le SQL, derrière le port |
| **Read model** | `edusync/adapters/*read_model*.py` | Lecture préparée pour un écran ; lecture seule |
| API | `modules/<module>/api` | Droits, lecture de la demande, appel d'une command ou d'une query, réponse. Pas de SQL |

## Limites
- Une seule base PostgreSQL ; ni bus, ni deuxième base, ni microservice.
- Les montants officiels se lisent à la source, jamais dans une copie en retard.
- Un read model enregistré (table ou vue préparée) n'est créé que si une mesure montre une lenteur.
- L'isolation par école (RLS) et l'audit s'appliquent aux commands comme aux queries.

## Contrôle
`tools/ci/architecture_guard.py`, lancé par les tests du serveur, refuse tout nouvel écart. Les écarts d'avant la règle
sont comptés dans `tools/ci/architecture_baseline.json` et ne peuvent que diminuer. Au 20/12/2026 : 913 requêtes SQL
dans `api`, 196 dans `application`, 12 modules sans couche `application`.

Le contrôle voit le SQL écrit en clair ; il ne remplace pas la relecture.

## Reprise de l'existant
Module par module, à comportement identique prouvé par les tests, la caisse et l'encaissement en premier.
