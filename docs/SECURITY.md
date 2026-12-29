# Guide de sécurité

## Contrôles en place

| Menace | Contrôle |
|---|---|
| Accès inter-tenant | Tenant issu du JWT + vérification d'appartenance + RLS PostgreSQL forcée ; ids étrangers ⇒ 404 |
| Vol de session | JWT 15 min en mémoire ; refresh opaque (seul le SHA-256 est stocké) en cookie httpOnly, Secure, SameSite=strict, rotation à chaque usage ; rejeu ⇒ révocation de toutes les sessions |
| Mot de passe volé | Validation depuis l'application mobile : dès qu'un téléphone est associé, aucune session web n'est créée (mot de passe, Google, Microsoft) sans accord sur ce téléphone |
| Force brute | Rate limit par IP et par e-mail (Redis), Argon2id, réponse et temps constants si l'utilisateur n'existe pas |
| Escalade de privilèges | Permissions vérifiées côté serveur sur chaque route ; un rôle ne peut accorder que des permissions détenues ; le dernier Tenant Admin ne peut être retiré |
| Upload malveillant | Liste blanche d'extensions, contrôle par signature binaire, rejet des macros Office, taille max, nom de fichier assaini, antivirus ClamAV, quarantaine |
| Injection SQL | ORM paramétré exclusivement ; `LIKE` échappé |
| Traversée de chemin | Clés de stockage générées par le serveur ; garde `resolve()` sur le stockage local |
| Falsification d'audit | Trigger PostgreSQL bloquant UPDATE/DELETE + chaîne SHA-256 vérifiable (`/audit/verify`) |
| XSS / clickjacking | React (échappement), CSP stricte, `X-Frame-Options`, `nosniff` ; aperçus servis en blob |
| Secrets | Variables d'environnement uniquement ; refus de démarrer en UAT/PROD avec la clé par défaut |

## Validation des connexions depuis le téléphone

- Le secret du téléphone est dans le trousseau (iOS) ou le Keystore (Android), jamais sauvegardé ailleurs ; le serveur n'en garde que le SHA-256.
- La demande est liée au navigateur par un cookie httpOnly, vit 2 minutes et n'ouvre qu'une session (échange atomique).
- Nombre à deux chiffres à choisir parmi trois, contre les validations par réflexe ; un mauvais choix refuse la demande. 6 demandes par minute au plus.
- Seule la session d'un téléphone associé peut décider ou retirer un téléphone : ni un navigateur, ni une clé d'API.
- Un nouveau téléphone attend l'accord d'un téléphone associé. **Limite connue** : le tout premier téléphone n'est protégé que par le mot de passe
  (ou Google / Microsoft) ; un e-mail prévient la personne si l'envoi est configuré.
- Le jeton de session mobile n'est pas renouvelé à chaque usage (une réponse perdue sur le réseau déconnecterait la personne) ; il dure 60 jours
  glissants et tombe dès que le téléphone est retiré.
- Les alertes passent par Expo, Apple et Google : leur texte est générique, sans nom, adresse ni organisation.
- Réglages : `DOCUMIND_LOGIN_APPROVAL_ENABLED` (coupe-circuit), `DOCUMIND_LOGIN_APPROVAL_TTL_SECONDS`, `DOCUMIND_MOBILE_SESSION_TTL_DAYS`.
- Tout est tracé dans l'audit : `auth.device_enrolled`, `auth.approval_requested`, `auth.approval_approved`, `auth.approval_denied`, `auth.device_removed`.

## Recommandations de production

- `DOCUMIND_SECRET_KEY` ≥ 32 octets aléatoires, stockée dans Azure Key Vault / AWS Secrets Manager.
- PostgreSQL : rôle applicatif distinct du rôle de migration, chiffrement au repos, PITR.
- Stockage : chiffrement côté serveur (activé pour S3), versioning du bucket, accès privé uniquement.
- Activer ClamAV (`--profile antivirus`) ; le pipeline signale `not_configured` sinon.
- Terminer TLS au load balancer, HSTS est envoyé automatiquement en UAT/PROD.
