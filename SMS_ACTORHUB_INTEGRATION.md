# SMS — intégration ACTOR Hub (Kinshasa)

Statut : **adaptateur prêt, `SMS_ACTORHUB_REAL_CERTIFIED` = NON** tant qu'une vraie clé n'a pas été fournie et qu'un
premier SMS réel n'a pas été reçu sur Vodacom, Orange, Airtel et Africell.

## 1. Source du contrat

Le contrat a été lu le 2026-12-31 dans la documentation publique d'ACTOR Hub, pas reconstitué de mémoire :

* page « Développeurs » (`actorhub.cloud/developpeurs`) : authentification, envoi, segments, webhooks, codes d'erreur ;
* guide « Migration API SMS » (`actorhub.cloud/developpeurs/migration-api-sms`) : correspondance avec l'ancien format
  GSMA OneAPI (celui de l'adaptateur Orange), facturation au wallet en dollars, limites connues.

ACTOR Hub ne publie pas encore de référence OpenAPI ni de SDK officiel : l'adaptateur suit les exemples de la page.

## 2. Contrat implémenté (`backend/src/edusync/shared/messaging/sms_actorhub.py`)

| Élément | Implémentation |
|---|---|
| Base | `https://api.actorhub.cloud/v1` (`EDUSYNC_ACTORHUB_SMS_API_BASE`, HTTPS obligatoire) |
| Clé | fixe, sans expiration programmée : `Authorization: Bearer ahk_live_…` ; portées `sms:send` (envoi) et `sms:read` (contrôle de santé) |
| Envoi | `POST /sms/send`, corps `{"to": "+243…", "message": "…", "from": "EDUSYNC"}` |
| Preuve d'envoi | `201` avec `id` (identifiant gardé comme `provider_message_id`), `status: SUBMITTED`, `segments`, `encoding` |
| Doublons | en-tête `Idempotency-Key: edusync-delivery-<livraison>` : la même clé à chaque nouvel essai d'une livraison ; ACTOR Hub renvoie la première réponse pendant 24 h sans nouvel SMS |
| Erreurs | `429` → réessayable (`Retry-After`) ; `408`, `5xx` dont `503` → réessayable ; `402 SMS_NO_RATE` → numéro non couvert (hors +243) ; `401` → clé refusée ; `409` → conflit d'idempotence ; autres `4xx` (validation, Sender ID non autorisé, filtre) → définitif ; délai / réseau → réessayable |
| Débit | aucun quota publié : 5 SMS / seconde par worker (`EDUSYNC_ACTORHUB_SMS_MAX_TPS`), et `429` respecté |
| Santé | lecture authentifiée d'un identifiant impossible (`GET /sms/00000000-…`) : `400` / `404` = clé acceptée ; aucun SMS, rien de débité |
| Accusés | webhook signé `POST /api/v1/webhooks/actorhub/sms-dr` |

Statuts d'accusé : `DELIVERED` → **DELIVERED** ; `UNDELIVERED`, `EXPIRED` → FAILED (un `DELIVERED` ultérieur peut encore
le corriger) ; `SUBMITTED` → reste `SENT`.

Sécurité du webhook : en-tête `X-ActorHub-Signature: t=<horodatage>,v1=<hex>` ; HMAC-SHA256 de `<t>.<corps brut>` avec
le secret `whsec_…` (`EDUSYNC_ACTORHUB_SMS_WEBHOOK_SECRET`), vérifié sur le corps brut avant toute lecture JSON,
comparaison à temps constant, horodatage de plus de 5 minutes refusé, plusieurs `v1=` acceptés pendant une rotation du
secret. Un accusé simulé (`"simulated": true`) est ignoré en démonstration et en production. L'accusé est stocké une
seule fois (`provider_receipts`) puis appliqué par le worker, comme pour Orange.

## 3. Clé de test (sandbox)

Une clé `ahk_test_…` fait les mêmes contrôles qu'un envoi réel mais **n'envoie aucun SMS et ne débite rien**. EduSync
l'accepte seulement en développement local. En démonstration (staging) et en production, elle est refusée à trois
endroits : `Settings.assert_runtime_safe()` (démarrage refusé), la fabrique (`ACTORHUB_SANDBOX_KEY_REFUSED`) et
l'adaptateur (une réponse `sandbox` n'est jamais comptée comme un SMS envoyé, donc ne consomme pas les crédits d'une école).

En sandbox, un numéro qui finit par `9999` donne `UNDELIVERED`, par `9998` donne `EXPIRED`, les autres `DELIVERED`.

## 4. Longueur et facturation

ACTOR Hub facture **0,039 $ par segment** vers la RDC, sur un wallet en dollars débité à chaque envoi. GSM-7 : 160
caractères pour un segment, puis 153 par segment ; un seul caractère hors GSM-7 (emoji, « ê », « ô ») passe tout le
message en UCS-2 : 70 caractères, puis 67 par segment.

EduSync ne change rien à son calcul : `sms_units` réserve déjà les unités en comptant tout caractère accentué comme UCS-2
(prudent), et refuse les SMS de plus de 400 caractères. Le portefeuille SMS de chaque école fonctionne comme avant
(SMS_WALLET_MODEL.md) : EduSync achète chez ACTOR Hub, les écoles achètent leurs crédits chez EduSync.

## 5. Limites annoncées par ACTOR Hub (à vérifier au premier test réel)

1. **Nom d'expéditeur** : le champ `from` est contrôlé et enregistré, mais sur la route RDC l'envoi part pour l'instant
   sous l'identifiant du compte opérateur d'ACTOR Hub. Vérifier sur un téléphone Airtel que le SMS arrive bien
   (Airtel ne livre pas les SMS envoyés depuis un numéro).
2. **Accusés réels** : sur la route RDC, un vrai message reste `SUBMITTED` (pas encore d'accusé opérateur). Les envois
   resteront donc « Envoyé » et non « Reçu » tant qu'ACTOR Hub n'a pas ouvert les accusés.
3. **Sans Sender ID approuvé**, un envoi réel est refusé (`403`).
4. **Relance manuelle** : elle réutilise la clé d'idempotence de la livraison. Vérifier qu'une relance après un refus
   d'ACTOR Hub repart bien (et ne renvoie pas l'ancienne réponse pendant 24 h).
5. **Contrat commercial** : confirmer par écrit que l'usage pour plusieurs écoles clientes d'EduSync est autorisé.

## 6. Où saisir les valeurs (jamais dans le chat, jamais dans Git)

* **Local** : `.local/certification.env` (non versionné).
* **Staging / production (Coolify)** :
  * service *communications-worker* : `EDUSYNC_SMS_PROVIDER=actorhub`, `EDUSYNC_ACTORHUB_SMS_API_KEY` (secret),
    `EDUSYNC_ACTORHUB_SMS_SENDER_ID` ;
  * service *backend* (API) : `EDUSYNC_SMS_PROVIDER=actorhub`, `EDUSYNC_ACTORHUB_SMS_SENDER_ID`,
    `EDUSYNC_ACTORHUB_SMS_WEBHOOK_SECRET`. La clé API n'est donnée qu'au worker.
* **Webhook** dans l'espace ACTOR Hub (page « Webhooks sortants », rôle Administrateur) : URL
  `https://<domaine>/api/v1/webhooks/actorhub/sms-dr` et son secret `whsec_…` (le même que dans le backend).

Pour revenir à Orange, remettre `EDUSYNC_SMS_PROVIDER=orange` : les deux adaptateurs restent derrière le même port
`SmsProviderPort`, sans toucher au métier.
