# DocuMind — Architecture cible multiservices, socles métiers et certification

## Principes non négociables

- DocuMind reste le nom du produit.
- Le tenant reste la frontière de sécurité ultime. Un service est un périmètre fonctionnel interne à un tenant, jamais un tenant secondaire.
- Aucun tenant existant ne reçoit de service, socle, rôle ou donnée métier automatiquement.
- Les évolutions de schéma sont additives. Aucune migration ne supprime ou ne réécrit des données métier existantes.
- Les composants GED existants (documents, métadonnées, objets métier, workflows, groupes, permissions, pipeline Celery et signature utilisateur) sont réutilisés.
- Les installations de socles sont explicites, versionnées, idempotentes, auditées et réversibles dans la mesure où aucune donnée métier n'a été créée sur leur base.

## Modèle de portée

1. Tenant : client SaaS et frontière RLS.
2. Service : unité organisationnelle/fonctionnelle d'un tenant.
3. Service membership : association explicite d'un utilisateur à un service. L'appartenance active au tenant reste obligatoire.
4. Socle : définition versionnée installable dans un service.
5. Installation : instance d'un socle pour un service, avec version catalogue, configuration locale et empreinte de la définition installée.

Les documents, dossiers, types, objets métier et workflows doivent pouvoir être globaux au tenant ou associés à un service. Un document tenant-global est visible selon les règles tenant existantes; un document de service est accessible aux membres autorisés du service et aux administrateurs habilités. Les contrôles doivent être appliqués dans les services métier, les requêtes de recherche, les téléchargements, les relations, les exports, les workers et les politiques RLS. Masquer un élément dans l'interface ne constitue jamais une autorisation.

## Compatibilité des tenants existants

- `service_id` nullable pour les ressources migrées; NULL signifie tenant-global et conserve le comportement actuel.
- Première tranche implémentée en migration 0026 : dossiers et documents. Le contexte est sélectionné explicitement avec l'en-tête HTTP `X-Service-ID`, validé contre le tenant actif et l'affectation de l'utilisateur.
- Sans `X-Service-ID`, seules les ressources tenant-globales (`service_id IS NULL`) sont exposées. Avec un service actif, les ressources globales et celles de ce service sont visibles; les ressources des autres services sont exclues.
- Les types documentaires, objets métier, métadonnées, référentiels, workflows, exports et workers nécessitent encore l'extension de ce contrôle avant de considérer le cloisonnement multiservices comme complet.
- Pas de backfill automatique vers un service.
- Les utilisateurs sans affectation service conservent les droits tenant existants tant que l'administrateur n'a pas activé explicitement le mode de cloisonnement des services.
- L'activation du cloisonnement est une action administrative distincte, confirmée et auditée.
- Les jobs asynchrones reçoivent un contexte de portée explicite et ne déduisent jamais un service à partir de données client non fiables.

## Socles catalogue

Le catalogue global est immuable pour les clients. Une installation copie les définitions vers les ressources tenant/service en utilisant les designers existants. Les personnalisations sont enregistrées comme overrides locaux et ne modifient jamais le catalogue.

Socles initiaux :
- administration-finance-pme
- cabinet-comptable
- transit-transport
- rh-paie-formation
- ged-generique

Chaque manifeste décrit : profils, groupes, classes documentaires, objets métier de référence, propriétés, listes de valeurs, relations, workflows, permissions et tableaux de bord. Les identifiants techniques sont stables et namespacés. Aucun compte utilisateur, fournisseur, client, salarié, facture ou autre donnée réelle/fictive n'est créé par l'installation.

## Moteur d'installation

États : pending, planning, applying, completed, completed_with_warnings, failed, rolling_back, rolled_back.

Étapes :
1. Valider le manifeste et ses dépendances.
2. Calculer le plan (create / reuse / update-compatible / conflict / skip).
3. Présenter les conflits et demander une décision explicite pour les éléments incompatibles.
4. Acquérir un verrou par service et socle.
5. Appliquer les changements par lots avec clés d'idempotence.
6. Journaliser chaque ressource, sa provenance, son identifiant et son empreinte.
7. Marquer l'installation comme terminée seulement après validation.
8. En cas d'échec, reprendre depuis le dernier checkpoint; ne jamais supprimer les personnalisations.

Les suppressions de ressources installées ne sont pas automatiques. Une désinstallation désactive ou détache uniquement les ressources non utilisées et exige une prévisualisation.

## Certification documentaire

La certification est distincte de la signature électronique utilisateur existante.

- Le document original est conservé sans modification.
- Une copie de diffusion certifiée est produite par le pipeline documentaire.
- Calcul SHA-256 du binaire source et d'une représentation canonique des métadonnées.
- Cachet système via ECDSA P-256 ou RSA-PSS; clé privée dans Azure Key Vault ou HSM équivalent. Aucune clé privée dans PostgreSQL, le dépôt ou les variables en clair.
- Le QR code discret est positionné par défaut en bas à droite, 22 × 22 mm, marge de 10 mm; paramètres configurables par tenant/service/type.
- Le QR contient uniquement une URL HTTPS avec un identifiant aléatoire non prédictible. Aucun nom, email, identifiant métier ou métadonnée sensible n'est encodé dans le QR.
- La page de vérification affiche un statut cryptographique et documentaire, et uniquement les métadonnées autorisées.
- Statuts minimum : authentic, invalid_signature, document_modified, metadata_modified, revoked, superseded, not_found, verification_unavailable.
- Une nouvelle version documentaire invalide la certification de la version précédente pour l'usage courant, sans effacer son historique.
- Révocation motivée et auditée.
- Le QR et le cachet technique ne sont pas présentés comme une signature électronique qualifiée. Toute revendication de niveau juridique doit être évaluée séparément.

## Sécurité

- RLS FORCE sur toutes les nouvelles tables.
- Clés étrangères composites tenant_id + parent_id pour empêcher les références inter-tenant.
- Contrôles d'autorisation au niveau service et objet, y compris les routes de téléchargement et de vérification.
- Les identifiants de service fournis par le client sont toujours validés contre le tenant actif.
- Les secrets et opérations cryptographiques sont gérés côté serveur.
- Les logs ne contiennent ni contenu documentaire ni secrets.
- Tests négatifs obligatoires : tenant différent, service différent, membre retiré, document global, ressource désactivée, clé révoquée.

## Séquence de livraison

1. Finaliser et tester la fondation service et permissions.
2. Ajouter le scope aux documents/dossiers et sécuriser les chemins d'accès.
3. Étendre le scope aux types, objets métier, workflows, vues et connecteurs.
4. Livrer le catalogue et les modèles d'installation.
5. Livrer le moteur idempotent et les écrans de prévisualisation/conflits.
6. Livrer les cinq socles.
7. Livrer le service de certification, les clés, le pipeline PDF et la page publique de vérification.
8. Ajouter les tableaux de bord, observabilité, tests de charge, sécurité et guides d'exploitation.

## Critères de sortie

Une phase n'est déclarée terminée qu'après : migration testée sur copie de base, tests unitaires/API/RLS, tests de non-régression, documentation des permissions, preuve de reprise après échec et revue des changements de schéma. Les tests non exécutés doivent rester explicitement signalés.


## Implémentation disponible sur la branche multiservice

Cette section décrit le code actuellement présent; elle ne remplace pas les critères de sortie ci-dessus.

### Référentiels et portée de service
- Les types documentaires, types d'objets, objets métier et règles d'automatisation peuvent être globaux au tenant ou appartenir à un service.
- Les documents, dossiers et définitions de workflows restent visibles globalement ou dans leur service propriétaire.
- Les ressources de référence (types documentaires, types d'objets et objets métier) peuvent être partagées explicitement vers un service cible via les API `POST /services/{service_id}/shares` et `DELETE /services/{service_id}/shares/{share_id}`.
- La visibilité des objets partagés est appliquée aux recherches, listes et accès unitaires. Les comptes d'usage sont filtrés par service et par ACL documentaire.
- Le contexte navigateur `X-Service-ID` est autorisé par CORS, puis validé contre le tenant et l'affectation de l'utilisateur.

### Celery
- Le pipeline documentaire restaure `db.info["service_id"]` après rechargement du document dans chaque session worker.
- Le worker de réindexation restaure le même contexte.
- Les déclencheurs automatiques de workflows et les règles d'automatisation ne sélectionnent que les règles globales ou celles du service du document.
- Les tâches de workflow et leurs compteurs sont filtrés par service et par ACL du document.

### Moteur de socles — périmètre actuel
- Catalogue embarqué dans `backend/app/catalog/manifests`, disponible dans l'image backend.
- API de catalogue, prévisualisation et installation par service.
- Installation transactionnelle et idempotente des rôles et groupes; création de types documentaires et d'objets désactivés tant que leurs schémas de propriétés ne sont pas explicitement définis.
- Détection des conflits de codes et des dépendances de socles; journalisation des ressources dans `socle_installation_items`.
- Les propriétés des manifests, listes de valeurs, relations, workflows exécutables, dashboards et permissions de rôles sont signalés comme configuration à compléter. Aucun utilisateur, client, fournisseur ou document métier n'est créé. Les overrides sont conservés mais pas appliqués automatiquement.
- Une installation avec ces éléments incomplets est marquée `completed_with_warnings`, jamais comme entièrement prête à l'exploitation.

### Certification — code et prérequis d'exploitation
- API d'émission, de téléchargement, de vérification publique et de révocation.
- Le PDF source est conservé; le PDF certifié est une copie séparée, avec QR 22 × 22 mm à 10 mm du bord inférieur/droit.
- SHA-256 du PDF source et de la représentation canonique des métadonnées; cachet ECDSA ES256 via Azure Key Vault; identifiant aléatoire; vérification de l'intégrité de la source, des métadonnées, de la copie certifiée et de la signature.
- La route frontend publique `/verify/{verificationId}` affiche le résultat sans exposer de métadonnées en cas d'échec.
- Variables requises : `DOCUMIND_CERTIFICATION_KEY_VAULT_URL`, `DOCUMIND_CERTIFICATION_KEY_NAME`, et `DOCUMIND_CERTIFICATION_PUBLIC_BASE_URL` (HTTPS). `DOCUMIND_CERTIFICATION_KEY_VERSION` est facultative.
- La clé doit être une clé EC P-256 dans Key Vault et l'identité managée/application doit avoir les droits de signature et vérification. Sans ces ressources/configurations, l'émission ne peut pas fonctionner en production.
- Cette fonction est un cachet système d'intégrité et ne constitue pas une signature électronique qualifiée.

### Limites restant à lever avant production
- Enrichir les manifests avec des définitions de propriétés complètes (type, validations, valeurs autorisées, sensibilité) et installer ces définitions via les designers existants.
- Implémenter les listes de valeurs, relations et dashboards du catalogue; appliquer les mappings de permissions des rôles après validation explicite.
- Étendre et tester le contexte service aux connecteurs, exports, rapports, vues et tous les chemins secondaires non couverts par cette tranche.
- Exécuter migrations, Ruff, pytest, tests RLS et tests de non-régression sur le dernier SHA. La CI interrompue par des pushes successifs ne constitue pas une validation.
