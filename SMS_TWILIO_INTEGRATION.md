# SMS — intégration Twilio

Statut : **adaptateur prêt, `SMS_TWILIO_REAL_CERTIFIED` = NON** tant qu'un premier SMS réel n'a pas été reçu sur
Vodacom, Orange, Airtel et Africell.

Pourquoi Twilio : le compte s'ouvre en ligne et l'Account SID et l'Auth Token sont visibles tout de suite dans la
console ; pour la RDC, le nom d'expéditeur `EDUSYNC` passe sans enregistrement préalable. Prix lu sur
`twilio.com/en-us/sms/pricing/cd` : **0,2994 $ par segment**, paiement à l'usage sans abonnement.

## 1. Source du contrat

Lu le 2027-01-02 dans la documentation publique de Twilio, pas reconstitué de mémoire : ressource *Message*
(`/docs/messaging/api/message-resource`), sécurité des webhooks (`/docs/usage/webhooks/webhooks-security`), règles
SMS de la RDC (`/en-us/guidelines/cd/sms`) et compte d'essai (`/docs/usage/trials`). Le calcul de la signature a été
comparé au `RequestValidator` du SDK Python officiel de Twilio : même résultat.

## 2. Contrat implémenté (`backend/src/edusync/shared/messaging/sms_twilio.py`)

| Élément | Implémentation |
|---|---|
| Base | `https://api.twilio.com` (`EDUSYNC_TWILIO_SMS_API_BASE`, HTTPS obligatoire) |
| Identifiants | authentification HTTP Basic : Account SID (`AC…`) et Auth Token de la console |
| Envoi | `POST /2010-04-01/Accounts/{AccountSid}/Messages.json`, formulaire `To`, `From=EDUSYNC`, `Body` (1 600 caractères au plus), `StatusCallback` |
| Preuve d'envoi | `201` avec `sid` (`SM` + 32 caractères), gardé comme `provider_message_id` ; sans `sid` → réessayable |
| Erreurs | `429` / `20429` → réessayable (`Retry-After`) ; `408`, `5xx` → réessayable ; `401` / `20003` → identifiants refusés ; `21211`, `21614`, `21612`… → numéro non joignable ; `21408` → pays non autorisé dans les *Geo permissions* ; autres `4xx` → définitif ; délai / réseau → réessayable |
| Doublons | Twilio ne documente pas de clé d'idempotence à l'envoi : comme pour Orange, un délai dépassé reste réessayable |
| Santé | lecture du compte (`GET /2010-04-01/Accounts/{AccountSid}.json`) : `200` et compte actif = identifiants acceptés ; aucun SMS, rien de débité |
| Accusés | `POST /api/v1/webhooks/twilio/sms-status`, signés |

Statuts d'accusé : `delivered` → **DELIVERED** ; `undelivered`, `failed` → FAILED (avec le code d'erreur Twilio) ;
`queued`, `sending`, `sent` → reste `SENT`.

Sécurité des accusés : en-tête `X-Twilio-Signature` = Base64(HMAC-SHA1(Auth Token, adresse + paramètres triés par
nom)). L'adresse utilisée pour le contrôle est celle qu'EduSync a envoyée avec le SMS (construite depuis
`EDUSYNC_PUBLIC_APP_URL`), jamais celle vue derrière le proxy de Coolify ; le contrôle se fait avant toute lecture de
l'accusé, à temps constant. Sans Auth Token côté API, la route répond `404`. L'accusé est stocké une seule fois
(`provider_receipts`) puis appliqué par le worker. Rien à déclarer dans la console : l'adresse part avec chaque SMS.

## 3. Longueur et facturation

Twilio facture par segment (GSM-7 : 160 caractères, puis 153 ; un caractère hors GSM-7 passe le message en UCS-2 : 70,
puis 67). EduSync ne change rien : `sms_units` réserve déjà les unités en comptant tout caractère accentué comme UCS-2,
et le portefeuille SMS de chaque école fonctionne comme avant (SMS_WALLET_MODEL.md).

## 4. Compte d'essai et passage en compte payant

Selon Twilio, un compte d'essai n'envoie qu'à 5 numéros vérifiés au plus, dans le pays d'inscription, avec des modèles
de message fournis par Twilio (pas de texte libre). **EduSync ne peut donc fonctionner qu'avec un compte passé en
payant** : bandeau *Trial* ou bouton *Upgrade your account* de la console, profil, adresse, moyen de paiement et premier
solde. Puis autoriser la RDC dans *Messaging › Settings › Geo permissions* (sinon code `21408`).

## 5. Points à vérifier au premier test réel

1. Le nom `EDUSYNC` s'affiche bien sur Airtel, Vodacom, Orange et Africell.
2. Un SMS réel passe à « Reçu » (accusé `delivered` signé).
3. Le moyen de paiement accepté depuis la RDC (carte, PayPal) : le site ne le précise pas.

## 6. Où saisir les valeurs (jamais dans le chat, jamais dans Git)

* **Local** : `.local/certification.env` (non versionné).
* **Staging / production (Coolify)** :
  * service *communications-worker* : `EDUSYNC_SMS_PROVIDER=twilio`, `EDUSYNC_TWILIO_SMS_ACCOUNT_SID`,
    `EDUSYNC_TWILIO_SMS_AUTH_TOKEN` (secret), `EDUSYNC_TWILIO_SMS_SENDER_ID=EDUSYNC` ;
  * service *backend* (API) : `EDUSYNC_SMS_PROVIDER=twilio`, `EDUSYNC_TWILIO_SMS_AUTH_TOKEN` (le même, pour vérifier
    les accusés), `EDUSYNC_TWILIO_SMS_SENDER_ID=EDUSYNC`.

Pour changer de fournisseur, remettre `EDUSYNC_SMS_PROVIDER=d7`, `actorhub` ou `orange` : les adaptateurs restent
derrière le même port `SmsProviderPort`, sans toucher au métier.
