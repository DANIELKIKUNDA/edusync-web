# SMS — intégration D7 Networks

Statut : **adaptateur prêt, `SMS_D7_REAL_CERTIFIED` = NON** tant qu'un vrai jeton n'a pas été créé et qu'un premier SMS
réel n'a pas été reçu sur Vodacom, Orange, Airtel et Africell.

Pourquoi D7 Networks : le compte s'ouvre en ligne, et le titulaire crée lui-même son jeton d'API dans le portail D7,
sans attendre qu'on le lui envoie (10 SMS de test offerts). Prix lu le 2027-01-02 sur `d7networks.com/sms/congo/` :
**0,038 $** par SMS en envoi local (nom d'expéditeur enregistré), **0,237 $** en envoi international ; les quatre
opérateurs de la RDC sont couverts. Paiement à l'usage, sans abonnement.

## 1. Source du contrat

Le contrat a été lu le 2027-01-02 dans la documentation publique de D7 (`d7networks.com/docs`), pas reconstitué de
mémoire : pages « Send SMS », « Get Status » et « Receive SMS postback ».

## 2. Contrat implémenté (`backend/src/edusync/shared/messaging/sms_d7.py`)

| Élément | Implémentation |
|---|---|
| Base | `https://api.d7networks.com` (`EDUSYNC_D7_SMS_API_BASE`, HTTPS obligatoire) |
| Jeton | `Authorization: Bearer <jeton>` créé dans le portail D7 ; donné au seul *communications-worker* |
| Envoi | `POST /messages/v1/send`, un destinataire par requête : `messages[0]` = `channel: sms`, `recipients: ["+243…"]`, `content`, `msg_type: text`, `data_coding: auto` ; `message_globals` = `originator` (EDUSYNC), `report_url`, `tag` |
| Preuve d'envoi | `200` avec `request_id` (gardé comme `provider_message_id`) et `status: accepted` ; sans `request_id` → réessayable (`NO_PROVIDER_PROOF`) |
| Doublons | D7 ne documente pas d'`Idempotency-Key` : la clé `edusync-delivery-<livraison>` part dans `tag`, pour retrouver un envoi douteux dans l'historique D7 |
| Erreurs | `429` → réessayable (`Retry-After`) ; `408`, `5xx` → réessayable ; `401` → jeton refusé ; `402 INSUFFICIENT_CREDIT` → crédit D7 épuisé ; `403`, `422`, autres `4xx` → définitif ; délai / réseau → réessayable |
| Débit | aucun quota publié : 5 SMS / seconde par worker (`EDUSYNC_D7_SMS_MAX_TPS`), et `429` respecté |
| Santé | lecture authentifiée d'un identifiant impossible (`GET /report/v1/message-log/00000000-…`) : `404` = jeton accepté ; aucun SMS, rien de débité |
| Accusés | `POST /api/v1/webhooks/d7/sms-dr/<secret>` |

Statuts d'accusé : `delivered` → **DELIVERED** ; `un_delivered`, `not_reachable`, `spam_content`,
`insufficient_credit` → FAILED ; `sent`, `scheduled` → reste `SENT`.

Sécurité des accusés : D7 ne documente **aucune signature**. Comme pour Orange, l'adresse contient un secret impossible
à deviner (`EDUSYNC_D7_SMS_DR_SECRET`, 24 caractères au moins, comparé à temps constant) ; une adresse fausse répond
`404`. Le worker construit l'adresse à partir de `EDUSYNC_PUBLIC_APP_URL` et l'envoie avec chaque SMS (`report_url`) :
rien à déclarer dans le portail D7. D7 annonce un envoi en formulaire avec un exemple en JSON : les deux sont acceptés.
L'accusé est stocké une seule fois (`provider_receipts`) puis appliqué par le worker.

## 3. Longueur et facturation

D7 facture par segment (GSM-7 : 160 caractères, puis 153 ; un caractère hors GSM-7 passe le message en UCS-2 : 70, puis
67). EduSync ne change rien à son calcul : `sms_units` réserve déjà les unités en comptant tout caractère accentué comme
UCS-2 (prudent). Le portefeuille SMS de chaque école fonctionne comme avant (SMS_WALLET_MODEL.md).

## 4. Points à vérifier au premier test réel

1. **Nom d'expéditeur** : D7 demande d'enregistrer `EDUSYNC` auprès de son support (4 à 10 jours annoncés) ; le tarif
   local en dépend. Vérifier sur un téléphone Airtel que le SMS arrive avec ce nom (Airtel ne livre pas les SMS envoyés
   depuis un numéro).
2. **Accusés** : vérifier qu'un SMS réel passe bien à « Reçu » (accusé `delivered` reçu sur l'adresse secrète).
3. **Relance** : sans idempotence côté D7, un délai dépassé puis une relance peuvent envoyer le SMS deux fois ; le `tag`
   permet de le voir dans l'historique D7.
4. **Recharge** : le site de D7 n'indique pas les moyens de paiement (Mobile Money non annoncé).

## 5. Où saisir les valeurs (jamais dans le chat, jamais dans Git)

* **Local** : `.local/certification.env` (non versionné).
* **Staging / production (Coolify)** :
  * service *communications-worker* : `EDUSYNC_SMS_PROVIDER=d7`, `EDUSYNC_D7_SMS_API_TOKEN` (secret),
    `EDUSYNC_D7_SMS_ORIGINATOR`, `EDUSYNC_D7_SMS_DR_SECRET` ;
  * service *backend* (API) : `EDUSYNC_SMS_PROVIDER=d7`, `EDUSYNC_D7_SMS_ORIGINATOR`, `EDUSYNC_D7_SMS_DR_SECRET` (le même).
    Le jeton n'est donné qu'au worker.

Pour changer de fournisseur, remettre `EDUSYNC_SMS_PROVIDER=actorhub` ou `orange` : les adaptateurs restent derrière le
même port `SmsProviderPort`, sans toucher au métier.
