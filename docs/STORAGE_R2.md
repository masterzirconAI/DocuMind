# Infrastructure & stockage — Cloudflare R2

Module Pilote **Infrastructure & stockage** (`/platform/infrastructure`), réservé à la capacité plateforme
`platform:administer`. Ajout additif : aucune table, colonne ou route existante n'est renommée ni supprimée.

## 1. Architecture (constat et choix)

| Constat dans le code existant | Décision |
|---|---|
| Backend FastAPI + SQLAlchemy (et non Django) | Le module suit les conventions FastAPI du projet |
| `app/storage/base.py` : abstraction `StorageBackend` (local, S3, Azure) | Étendue en interface **`StorageProvider`** (alias) avec le contrat document ; `CloudflareR2StorageProvider` dans `app/storage/r2.py` |
| `documents.storage_provider` mémorise le stockage de chaque document | R2 s'applique aux **nouveaux** documents ; les anciens restent lisibles là où ils sont, sans migration de fichiers |
| `documents` (GUID, `service_id`, `current_version`, `sha256`) et `document_versions` (numéro, nom, type MIME, taille, SHA-256, chemin, auteur, date) | Réutilisés. Seule une colonne `document_versions.status` est ajoutée |
| Secrets chiffrés Fernet (`app/security/secrets.py`) | Réutilisé pour les clés R2 |
| Celery + beat | Tâche quotidienne `documind.storage_reconcile` (lecture seule) |
| Contrôle d'accès tenant + service (`get_owned`, en-tête `X-Service-ID`, RLS) | Seul mécanisme d'autorisation ; les clés d'objet sont **reconstruites côté serveur** à partir des entités vérifiées |

Correspondance avec les champs demandés : `document_guid` = `documents.id`, `tenant_guid` = `documents.tenant_id`,
`service_guid` = `documents.service_id`, `version_guid` = `document_versions.id`, `storage_key` = `storage_path`,
`original_filename` = `file_name`, `checksum_sha256` = `sha256`, `created_by` = `author_id`.

## 2. Rangement dans le bucket

```
documind-ai-storage/
  tenants/{tenant_guid}/services/{service_guid | _global}/documents/{document_guid}/versions/v000001.pdf
```

* un seul bucket privé, préfixes logiques par organisation et par service ;
* `_global` = documents de l'espace commun d'une organisation (sans service) ;
* chaque version est un objet distinct, jamais écrasé ; numérotation à 6 chiffres ;
* préfixe technique `_documind-healthcheck/` pour l'essai d'écriture, nettoyé aussitôt.

Les autres stockages (local, S3, Azure) gardent leur format historique de clés : aucun changement pour les
déploiements existants.

## 3. Flux

**Dépôt / nouvelle version / restauration**
1. authentification, organisation et service vérifiés (code existant) ;
2. numéro de version calculé **sous verrou de ligne** sur le document (`SELECT … FOR UPDATE`) ;
3. ligne `storage_operations` *pending* validée dans sa propre transaction ;
4. envoi à R2 avec somme de contrôle SHA-256 vérifiée par R2 (`ChecksumSHA256`), puis `HEAD` (taille + empreinte) ;
5. opération *available*, puis création de la version et mise à jour de `current_version` dans la transaction métier.

En cas d'échec : opération *failed* (erreur assainie), **aucune version créée**, réponse `502 storage_unavailable`,
nouvel essai possible (même clé jamais publiée, donc pas de doublon). Restaurer une version crée une nouvelle version
(`POST /documents/{id}/versions/{n}/restore`).

**Téléchargement** : `GET /documents/{id}/versions/{n}/download-url` renvoie une URL présignée R2 valable
**5 minutes** (max. 15), après les mêmes contrôles d'accès. Le téléchargement en flux existant
(`/documents/{id}/download`) reste disponible. Seules les versions `available` sont téléchargeables.

**Cohérence** : `POST /platform/infrastructure/storage/reconcile` (et tâche quotidienne) liste le bucket et la base,
signale les objets orphelins et les versions sans objet. **Rien n'est supprimé automatiquement.**

## 4. API (préfixe `/api/v1`)

| Méthode | Route | Rôle |
|---|---|---|
| GET | `/platform/infrastructure/database-health` | dernier contrôle + historique |
| POST | `/platform/infrastructure/database-health/test` | test réel (`SELECT 1`, délai 5 s) |
| GET | `/platform/infrastructure/storage/config` | configuration (secrets masqués) |
| PUT | `/platform/infrastructure/storage/config` | enregistrer / changer les identifiants |
| POST | `/platform/infrastructure/storage/test-connection` | `{ "write_test": true }` |
| POST | `/platform/infrastructure/storage/enable` · `/disable` | activation après test réussi |
| POST | `/platform/infrastructure/storage/reconcile` | contrôle de cohérence |
| GET | `/platform/infrastructure/storage/operations?status=` | 100 dernières opérations |
| GET | `/documents/{id}/versions/{n}/download-url` | lien de téléchargement court |
| POST | `/documents/{id}/versions/{n}/restore` | restaurer comme nouvelle version |

Résultats de test : `CONNECTED`, `INVALID_CREDENTIALS`, `BUCKET_NOT_FOUND`, `ACCESS_DENIED`,
`ENDPOINT_UNREACHABLE`, `CONFIGURATION_ERROR` (HeadBucket → ListObjectsV2 → PUT/HEAD/DELETE sous le préfixe technique).

## 5. Configurer Cloudflare R2

1. Tableau de bord Cloudflare → R2 → créer le bucket `documind-ai-storage`, **juridiction UE** recommandée, accès public désactivé.
2. R2 → *Manage API tokens* → jeton *Object Read & Write* limité à ce bucket. Noter l'Account ID, l'Access Key ID et le Secret.
3. DocuMind → Pilote → **Infrastructure & stockage** : saisir Account ID (l'adresse se remplit), bucket, région `auto`,
   les deux clés → *Enregistrer* → *Tester la connexion* avec essai d'écriture → *Activer*.
4. Rotation : saisir les nouvelles clés et enregistrer. R2 est alors désactivé pour les nouveaux documents jusqu'au
   prochain test réussi ; les documents déjà dans R2 restent lisibles. Aucun redéploiement nécessaire.

## 6. Variables d'environnement

| Variable | Rôle |
|---|---|
| `DOCUMIND_ENCRYPTION_KEY` | clé Fernet qui chiffre les identifiants R2 (générée par `deploy/generate-secrets.sh`). **La changer rend les clés stockées illisibles** : ressaisir alors les identifiants |
| `DOCUMIND_STORAGE_PROVIDER` | stockage par défaut quand R2 est désactivé (`local`, `s3`, `azure_blob`) |

Aucune clé R2 dans l'environnement, le code ou Git : elles ne vivent que chiffrées en base.

## 7. Sécurité

* bucket privé, HTTPS obligatoire, signature AWS V4, adressage *path-style* ;
* secrets chiffrés au repos, jamais renvoyés (indice `…1234` seulement), jamais journalisés ;
* isolation : la clé d'objet n'est jamais une autorisation, elle est recalculée depuis le document vérifié ;
  changer un GUID dans une requête renvoie 404 ;
* URL présignées courtes, téléchargements et liens journalisés dans l'audit de l'organisation ;
* validation des fichiers existante (taille, type MIME, extension, antivirus), SHA-256 bout en bout ;
* actions d'administration journalisées (`platform.storage_*`, `platform.database_health_checked`).

**RGPD** : un bucket privé ne suffit pas à garantir la conformité. Avant des documents clients réels : juridiction UE
du bucket, DPA Cloudflare, registre des traitements, durées de conservation.

## 8. Tests

`backend/tests/test_storage_r2.py` (API S3 simulée par **moto**, erreurs d'authentification par *Stubber* botocore) :
statuts de connexion, envoi / lecture / suppression / URL présignées / somme de contrôle, deux organisations et trois
services, versions v000001 → v000003, restauration en v000004, isolation (autre organisation, autre service, GUID
échangé, collègue hors service), échec d'envoi sans version créée, réconciliation, désactivation, santé de la base
(connexion réussie et indisponible). La suite complète existante reste verte.

**À valider avec de vraies clés Cloudflare** : latence réelle, permissions du jeton, juridiction du bucket.

## 9. Déploiement

1. `pip install -r requirements.txt` (ajoute `boto3`) ; image Docker reconstruite par la CI.
2. Migration `0034` (`alembic upgrade head`, ou `supabase/migrations/20261220000100_smartged_infrastructure_storage.sql`
   sur Supabase **après accord**).
3. Configurer R2 dans le Pilote (section 5).

## 10. Retour arrière

1. Pilote → *Désactiver* : les nouveaux documents repartent vers le stockage par défaut. Les documents déjà dans R2
   restent lisibles tant que la configuration existe : **ne pas supprimer la configuration ni le bucket** sans avoir
   d'abord recopié ces documents.
2. Revenir au code précédent : `alembic downgrade 0033` supprime les trois tables et la colonne `status`
   (uniquement si aucun document n'est stocké dans R2, sinon leurs références resteraient sans configuration).

## 11. Limites connues

* Pas de migration automatique des documents existants vers R2 (volontaire : aucun déplacement silencieux).
* Envoi en une requête (fichiers jusqu'à la taille maximale autorisée par DocuMind) ; pas encore d'envoi multipart
  ni d'envoi direct navigateur → R2 (les URL présignées d'envoi existent dans le provider mais ne sont pas exposées).
* La version n'existe en base qu'une fois disponible : les états *pending* / *failed* sont suivis dans
  `storage_operations` ; `deletion_pending` est prévu pour une future suppression différée.
* Le visualiseur continue d'utiliser le flux authentifié ; les URL présignées servent au téléchargement explicite.
