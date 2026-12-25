# PROJECT_STATUS — Doctasens AI (ex-DocuMind AI / SmartGED)

_Dernière mise à jour : 25 décembre 2026 — poste de traitement (OnBase / M-Files) et modes Traitement / Configuration, risques par métier, OCR paramétrable, moteur RAG ; annonces en pop-up, formulaires modernisés, gestion des utilisateurs, SSO, SMTP, stockage multi-fournisseurs. v1.2 : Infrastructure & stockage (Cloudflare R2), vue administrateur Pilote, édition des utilisateurs, nouvelle page de connexion. v1.1 : agents IA spécialisés, gestion de projet IA, connecteurs S3 / Azure Blob / Google Drive / SFTP, compte Pilote initial. v1.0 : réponses de Lina et Victor en direct, aperçu Word/Excel/PowerPoint/TIFF, signature électronique, multiservices et socles métier (PR n°1 fusionnée), certification documentaire, interface en anglais, version mobile, tests de bout en bout en CI_

Dépôt : https://github.com/masterzirconAI/DocuMind (branches `main`, `dev`) — miroir historique : yassineelhif5-pixel/SmartGED

## Modules développés

| Module | Backend | Frontend | Tests |
|---|---|---|---|
| Réponses de Lina et Victor affichées au fil de l'eau (SSE, compatible OpenAI, Anthropic, Gemini, Azure) | ✅ | ✅ | ✅ |
| Aperçu navigateur des fichiers Word (HTML nettoyé, iframe sans script), Excel (tableaux par feuille), PowerPoint (texte des diapositives) et TIFF multipage (pages PNG), conversion serveur mise en cache | ✅ | ✅ | ✅ |
| Signature électronique simple (eIDAS SES) : signataires membres ou externes, en parallèle ou dans l'ordre, lien personnel à usage unique, signature dessinée, preuves (horodatage, IP, empreinte SHA-256), refus motivé, relances automatiques, version signée avec page de certificat, page « Signatures » | ✅ | ✅ page publique de signature (mobile) | ✅ + Playwright |
| Multiservices (départements) : services, affectations, en-tête `X-Service-ID`, cloisonnement des documents, dossiers, types, objets et workflows ; partage explicite de référentiels entre services ; sélecteur de service, page d'administration | ✅ | ✅ | ✅ |
| Socles métier versionnés (GED générique, Administration & Finance PME, Cabinet comptable, RH Paie Formation, Transit Transport) : aperçu, conflits, dépendances, installation idempotente par service | ✅ | ✅ | ✅ |
| Certification documentaire de l'organisation (Azure Key Vault, QR code, page publique de vérification limitée en débit, révocation) — « non configurée » sans clé | ✅ | ✅ visionneuse + page de vérification | ✅ (Key Vault simulé) |
| Interface en anglais : sélecteur FR/EN, dates et tailles selon la langue, écrans principaux et parcours publics traduits (repli en français pour le reste) | — | ✅ | ✅ |
| Version mobile : menu latéral, barre du haut compacte, aucun débordement horizontal sur les écrans principaux | — | ✅ | ✅ Playwright mobile |
| Configuration, logs JSON corrélés, erreurs normalisées | ✅ | — | ✅ |
| Multi-tenant (tenant_id + RLS FORCE sur 20 tables) | ✅ | ✅ sélecteur d'organisation | ✅ API + RLS |
| Provisioning tenant (plan, quotas, modules, rôles, admin, dossiers, types de départ) | ✅ | ✅ Pilot | ✅ |
| Suspension / réactivation de tenant | ✅ | ✅ | ✅ |
| Authentification (Argon2id, JWT + refresh rotatif, détection de rejeu, rate limit) | ✅ | ✅ | ✅ |
| RBAC (permissions, rôles système et personnalisés, anti-escalade) | ✅ | ✅ | ✅ |
| Utilisateurs (ajout, invitation, rôles, désactivation, retrait, garde dernier admin) | ✅ | ✅ | ✅ |
| Dossiers (arborescence, renommage, déplacement anti-cycle, suppression → corbeille) | ✅ | ✅ | ✅ |
| Documents (upload sécurisé, doublons, versions, check-in/out, corbeille, purge, copie, relations, tags) | ✅ | ✅ | ✅ |
| Stockage objet (local dev, S3, Azure Blob) | ✅ | — | ✅ local |
| Pipeline asynchrone Celery (retry, DLQ, files prioritaires, étapes idempotentes) | ✅ | ✅ centre de traitement | ✅ |
| OCR (couche texte PDF + Tesseract, confiance, positions des mots) | ✅ | ✅ onglet Texte | ✅ OCR réel |
| Antivirus ClamAV (INSTREAM) | ✅ | ✅ statut | ⚠️ non testé sans démon |
| Types documentaires & Metadata Designer (versioning de schéma) | ✅ | ✅ | ✅ |
| Validation humaine des métadonnées | ✅ | ✅ centre de validation | ✅ |
| Recherche plein texte + filtres (métadonnées, tags, dates, statut) | ✅ | ✅ | ✅ |
| Tableau de bord (KPI réels) | ✅ | ✅ | ✅ |
| Audit append-only chaîné + vérification + export CSV | ✅ | ✅ | ✅ |
| Vues de documents partagées (admin, défaut organisation) et personnelles (défaut utilisateur) | ✅ | ✅ barre de vues | ✅ |
| Filtres avancés (dates, tag, mes documents, objet lié, valeurs de métadonnées) | ✅ | ✅ | ✅ |
| Référentiels : types d'objets configurables + fiches (fournisseur, client, projet…) | ✅ | ✅ | ✅ |
| Liens document ↔ objet, champ « référence », alimentation automatique des métadonnées | ✅ | ✅ onglet Objets liés | ✅ |
| Fournisseurs IA (Anthropic, OpenAI, Azure OpenAI, Gemini, compatible OpenAI), clés chiffrées, retry + secours | ✅ | ✅ | ✅ formats réels simulés |
| Classification automatique (seuil, suggestion pour l'humain) | ✅ | ✅ bandeau de suggestion | ✅ |
| Extraction des métadonnées (confiance, page, texte source, garde-fous) | ✅ | ✅ badges IA | ✅ |
| Prompt Studio : versions, test avant publication, rollback | ✅ | ✅ | ✅ |
| Registre de consommation idempotent, tarifs versionnés, quota de crédits | ✅ | ✅ onglet Consommation | ✅ |
| Résumé de document (Lina) | ✅ | ✅ | ✅ |
| Découpage des lots PDF : détection structure + IA, revue page par page, documents enfants liés, original archivé | ✅ | ✅ écran de découpage | ✅ |
| Index de connaissances : passages (chunks) par page, plein texte, embeddings pgvector si configurés, réindexation | ✅ | ✅ carte « Index de connaissances » | ✅ |
| Recherche hybride (mots-clés + sens, fusion RRF, seuil de similarité) | ✅ | ✅ recherche globale instantanée | ✅ |
| Assistant Lina (RAG) : réponses sourcées, citations vérifiées, périmètre document / dossier, historique | ✅ | ✅ page Lina + « Demander à Lina » | ✅ |
| Workflows : circuits multi-étapes (utilisateur ou rôle, « un seul » / « tous »), déclenchement manuel ou automatique à la publication avec conditions sur métadonnées, délais, rappels, escalade | ✅ | ✅ concepteur, « Mes tâches », onglet « Circuits » | ✅ |
| Notifications dans l'application (cloche) + e-mail si SMTP configuré | ✅ | ✅ | ✅ |
| Partage externe par lien sécurisé : 1 document, plusieurs (espace avec recherche/filtre) ou filtre dynamique (dossier, type, tag) ; permission `document:share` accordée par l'admin ; expiration, mot de passe, lecture seule, journal d'accès, révocation | ✅ | ✅ sélection multiple, page « Partages externes », portail destinataire `/s/<lien>` | ✅ |
| Connecteurs d'import : boîte e-mail IMAP (expéditeurs/domaines autorisés, pré-classement, centre de validation), SharePoint (Graph), dossier surveillé ; API par clés `dmk_` ; webhooks signés HMAC avec relances | ✅ | ✅ page « Intégrations » | ✅ |
| Console Pilote : packs, licences supplémentaires, modules/composants par tenant, accès et mots de passe des utilisateurs, connecteurs pour un/plusieurs/tous les tenants | ✅ | ✅ « Gérer » sur chaque tenant, « Licences & facturation » | ✅ |
| Demandes de licence : utilisateur → admin → Pilote, coût annuel calculé, ligne de facturation ; grille de prix par module (par utilisateur ou par organisation) | ✅ | ✅ pages « Licences » et Pilote | ✅ |
| Support : icône « signaler un problème » avec pré-synthèse éditable des erreurs récentes, tickets, file Pilote par tenant (ouverts/fermés), consultation tracée du contenu | ✅ | ✅ | ✅ |
| Victor, orchestrateur IA : recherche, comptage, rapports, création de filtres — strictement dans les droits de l'utilisateur | ✅ | ✅ page Victor | ✅ |
| Matrice d'accès par type de document (rôles + groupes de sécurité), filtres partagés avec utilisateurs/rôles/groupes, droit de téléchargement par rôle | ✅ | ✅ éditeur de rôle (types accessibles, téléchargement), « Groupes de sécurité », partage de filtre depuis la barre des vues | ✅ |
| Classeurs par mot-clé primaire, règles de nommage automatiques, unicité par checksum (avertir / refuser), lookup de métadonnée vers une classe de référence ou un autre type de document, OCR par tenant et par type | ✅ | ✅ éditeur de type (nommage, classeur, OCR, lookup), page « Classeurs » | ✅ |
| Workflows à états (designer : états, transitions, qui a le droit, conditions, commentaire obligatoire, modèle d'e-mail par étape) ; gestionnaires d'événements (création, modification, ouverture, suppression…) avec conditions et actions | ✅ | ✅ designer graphique (glisser les états, relier, règles par transition), boutons de transition dans le document, page « Événements & règles » | ✅ |
| Reporting : rapports personnels, rapports d'organisation (admin, lecture seule pour les utilisateurs), partage soumis à validation de l'admin (re-validation après modification), 2 dimensions, somme/moyenne de métadonnée, rapports de workflow, export CSV, calcul avec les droits du lecteur | ✅ | ✅ page « Reporting » avec aperçu en direct | ✅ |
| Motif obligatoire pour tout refus ou mise en attente (document, tâche, état) ; filtre intégré « Refusés ou en attente » ; règle de relance avec escalade aux admins | ✅ | ✅ bandeau motif, menu document, réglage de la relance | ✅ |
| Demandes d'information à un collègue (pour info / demande de complément, échéance, relance) | ✅ | ✅ page « Demandes d'info », onglet document | ✅ |
| Envoi par e-mail d'un ou plusieurs documents : pièce jointe ou lien externe, message pré-rempli selon l'étape du workflow | ✅ | ✅ menu document et sélection multiple | ✅ |
| Notes (privées ou partagées), discussions avec mentions, historique des modifications, changement de propriétaire | ✅ | ✅ onglets du document | ✅ |
| Événements & logs : console admin (audit, traitements, règles, webhooks, connecteurs, partages, notifications) avec filtres et purge des journaux opérationnels ; vue Pilote regroupée par tenant. L'audit reste infalsifiable et non purgeable | ✅ | ✅ | ✅ |
| Accueil « En attente de moi » : à approuver, intervention attendue, avis demandés, mes documents refusés / en attente, mes circuits ; rapports épinglés | ✅ | ✅ | — |
| Glisser-déposer de fichiers sur la liste des documents (OCR et détection des métadonnées ensuite) | — | ✅ | — |
| Visionneuse : panneau à droite ou flottant (déplaçable, réductible), aperçu en grand ; vue côte à côte de 2 à 4 documents | — | ✅ | — |
| Menu document complet : extraction (check-out), e-mail, demande d'information, mise en attente / levée, refus motivé, découpage par pages (y compris d'un document déjà issu d'un découpage), corbeille, destruction définitive (admin) ; propriétés : titre, dossier, type, tags, propriétaire, GUID | ✅ | ✅ | ✅ |
| Invitations par lien à usage unique (e-mail si SMTP, sinon lien affiché à l'admin), renvoi d'invitation, « mot de passe oublié » sans divulgation des comptes | ✅ | ✅ page publique « choisir mon mot de passe » | ✅ |
| Équipe plateforme : Pilotes, groupe support (files de tickets de tous les tenants), auditeurs ; garde du dernier super admin | ✅ | ✅ page « Équipe plateforme » | ✅ |
| Victor enregistre des rapports dans le module Reporting | ✅ | ✅ | ✅ |
| Gestionnaires d'événements sur les fiches de référentiel (création, modification, ouverture, suppression) : notifier, renseigner un attribut | ✅ | ✅ | ✅ |
| Purge automatique de la corbeille selon la durée de conservation de l'organisation ; notes rattachées à une page | ✅ | ✅ | ✅ |
| Conservation (records management) : durée par type à compter de l'entrée ou d'une date métadonnée, échéance → revue / archivage / destruction proposée, file de décision (détruire, prolonger, archiver, conserver), aucune destruction sans décision ; blocage juridique (legal hold) qui fige le document | ✅ | ✅ éditeur de type, menu document, page « Conservation » | ✅ |
| Factures : émission par le Pilote à partir des lignes de facturation, numérotation annuelle continue, TVA, coordonnées émetteur / client figées, PDF A4, statut payée / annulée (lignes refacturables), notification à l'admin | ✅ | ✅ onglet « Factures » Pilote, factures et coordonnées côté organisation | ✅ PDF vérifié |
| Changement de mot de passe imposé après réinitialisation ; navigation masquée selon les modules du tenant ; logo | ✅ | ✅ | — |
| Schéma PostgreSQL dédié (`DOCUMIND_DB_SCHEMA`) + migrations SQL Supabase | ✅ | — | ✅ base vierge |
| Déploiement : image unique API/worker/planificateur (rôle en argument), compose de production avec HTTPS automatique, sauvegardes, mises à jour et retour arrière par tag, CI qui publie les images sur GHCR, déploiement SSH manuel | ✅ | ✅ image nginx | ✅ configs validées, rôles testés |
| **Agents IA spécialisés** (partie 13) : 9 agents fournis (Lina, chef de projet, Scrum Master, PMO, architecte, tech lead, business analyst, QA, expert documentaire) + agents personnalisés (prompt, fournisseur, modèle, outils, sources, rôles autorisés, quotas mensuels de crédits et quotidiens par utilisateur) ; boucle outil (recherche, lecture, questions documentaires, rapports, analyse projet, capacité) filtrée par permissions et modules ; toute action qui modifie (créer tâche / risque, changer un statut, créer une vue) attend la confirmation de l'utilisateur | ✅ | ✅ page « Agents IA » (catalogue, discussion, cartes Confirmer / Refuser, éditeur admin) | ✅ |
| **Gestion de projet IA** (partie 14) : projets cycle en V / Scrum / Kanban / hybride, membres et rôles, épopées, stories, tâches, anomalies, livrables, dépendances (cycles refusés, « terminé » bloqué tant qu'une dépendance est ouverte), jalons, sprints (démarrage, clôture avec report, revue, rétrospective), vélocité, burndown, risques (matrice probabilité × impact), affectations et capacité multi-projets (surcharges), daily, analyse de santé et prévision de fin, portefeuille, « mes tâches » | ✅ | ✅ portefeuille, carte de capacité, projet en 6 onglets (vue d'ensemble, tableau Kanban glisser-déposer, backlog & sprints, planning Gantt, risques, équipe) | ✅ |
| **Connecteurs** Amazon S3 (signature SigV4), Azure Blob (SAS), Google Drive (compte de service, Google Docs exportés en PDF), SFTP (empreinte de clé hôte obligatoire, mot de passe ou clé privée, déplacement après import) | ✅ | ✅ page Intégrations | ✅ dont vrai serveur SSH de test |
| **Compte Pilote initial** : e-mail pré-rempli (`yassine.elhif@zirconai.fr`) dans le modèle de production, mot de passe fort généré par `deploy/generate-secrets.sh`, jamais dans Git | ✅ | — | ✅ |
| **Infrastructure & stockage** (Pilote) : santé de la base (test réel `SELECT 1`, fournisseur, version, latence, erreurs classées), configuration **Cloudflare R2** (clés chiffrées jamais renvoyées, test S3 réel avec essai d'écriture, activation après test réussi, rotation sans redéploiement), `StorageProvider` + `CloudflareR2StorageProvider`, rangement `tenants/{id}/services/{id}/documents/{id}/versions/v000001`, SHA-256 vérifié, verrou de version, opérations tracées, liens présignés 5 min, restauration de version, réconciliation sans suppression. Voir `docs/STORAGE_R2.md` | ✅ | ✅ page « Infrastructure & stockage » | ✅ moto (R2 simulé) — à valider avec de vraies clés |
| **Pilote · Gestion des tenants** : vue administrateur d'une organisation en lecture seule (60 min, sans renouvellement, journalisée dans l'organisation) | ✅ | ✅ bandeau, boutons d'écriture masqués | ✅ |
| **Édition des utilisateurs** (admin et Pilote) : nom, e-mail de connexion (sessions fermées, deux adresses prévenues), service, fonction, langue | ✅ | ✅ | ✅ |
| **Page de connexion** « pont technologique » (schéma animé) + aide « Pourquoi DocuMind ? » | — | ✅ | ✅ |

### Décembre 2026 — démo, domaines, SSO, SMTP
- **Démo gratuite 3 jours** depuis la page de connexion : organisation + administrateur + licence « Démo » créés d'un coup, bandeau compte à rebours, accès bloqué (`demo_expired`) à l'échéance ; le Pilote prolonge ou convertit (`POST /platform/tenants/{id}/trial`). Migration 0035.
- **Domaines autorisés** (`tenant_domains`, migration 0036) : ajout par le Pilote (vérifié d'office) ou par l'admin (preuve DNS TXT `doctasens-verification=…`, ou approbation Pilote). Domaines publics refusés. Les personnes du domaine ne peuvent être ajoutées que par l'organisation propriétaire ; son admin peut les rattacher, modifier, réinitialiser ; pas de démo avec une adresse du domaine.
- **Connexion Google et Microsoft** (OIDC code + PKCE, migration 0037) : configurée par le Pilote (`/platform/sso`, secret chiffré), boutons sur la page de connexion, liaison par sujet, e-mail vérifié obligatoire (Microsoft : annuaire fixe ou `xms_edov`), création automatique optionnelle via domaine vérifié.
- **SMTP configurable par le Pilote** (`/platform/email`, clé `email.smtp` chiffrée) : lu à chaque envoi (API et workers), repli sur les variables d'environnement, e-mail de test.
- Page de connexion : arbre intelligent, nouveau logo, mention « Données hébergées en Europe, sous RGPD » (Supabase eu-west-1), tampon ZirconShield.
- **Stockage au choix de l'administrateur** (migration 0038, `tenant_storage_profiles`) : plateforme, Cloudflare R2, Amazon S3 (ou compatible), Azure Blob, Azure Files ; test lecture/écriture obligatoire avant activation ; les documents gardent leur stockage (`storage_provider = "tp:…"`).
- **SSO par organisation** (migration 0039, `tenant_identity_providers`) : Google / Microsoft propre au tenant, réglé par l'admin (Utilisateurs → Connexion SSO) ou le Pilote (Gérer → SSO), obligatoire en option (admins et équipe plateforme exemptés), détecté depuis l'e-mail sur la page de connexion.
- **E-mails aux couleurs de l'organisation** : nom d'expéditeur, adresse de réponse, logo (Administration → E-mails & logo, ou Pilote → Gérer → E-mails) ; tous les e-mails en texte + HTML avec QR code Doctasens AI vers https://doctasensAI.zirconai.fr/About.
- **Page publique `/about`** (sans connexion) : fonctionnement dans un tenant, GED intelligente, options par organisation, sécurité, offres réelles (`GET /public/offers`).
- **Gestion des utilisateurs par l'admin** (migration 0040) : import Excel en deux temps (modèle avec liste des rôles, analyse : à créer / à mettre à jour / inchangé / erreurs, alertes, validation, puis exécution en arrière-plan avec progression en direct et liens d'invitation) ; sessions ouvertes (fermer une ou toutes) ; verrouillage après 5 mots de passe erronés (15 min) et déblocage par l'admin ; licences de modules par utilisateur dans la limite des places achetées.
- **Annonces** (migration 0041, menu « Annonces ») : tout membre peut signaler un problème (gravité mineure, importante ou critique), demander une information sur un sujet (réponse obligatoire) ou simplement informer. Destinataires : des personnes, des groupes ou des services ; toute l'organisation seulement avec `announcement:administer`. Le message s'affiche en pop-up jusqu'à ce que le destinataire le confirme ou y réponde ; il peut choisir « Plus tard » pour la session en cours. Côté expéditeur : vues, confirmations et réponses en direct, clôture possible. Garde-fous : 20 annonces par heure au maximum, auteur exclu des destinataires, membres inactifs ignorés, isolation par tenant (RLS). Une annonce critique part aussi par e-mail si le SMTP est configuré.
- **Formulaires et données modernisés** : icônes dans les champs, astérisque pour les champs obligatoires et mention « facultatif » sinon, liens libellé ↔ champ automatiques, messages d'erreur avec icône, listes déroulantes avec chevron, cases à cocher aux couleurs de la marque, sections dans les dialogues (FormSection), cartes de choix (ChoiceCard), avatars colorés. Écrans concernés : ajout d'utilisateur (avec filtre des rôles), membres, groupes.
- **Gestion des risques par métier** (migration 0042, menu « Risques », réglage Administration → Gestion des risques) : module activé par l'administrateur, éteint par défaut. Cinq modèles métier combinables (GED générique, Administration & Finance PME, Cabinet comptable, RH Paie Formation, Transit Transport) : chacun apporte ses catégories, son échelle d'impact et ses scénarios, 25 en tout. Exemples : factures fournisseurs échues avec coût estimé, doublons de factures, contrats à échéance, échéances fiscales des clients, fins de CDD, titres de séjour, visites médicales, habilitations, documents de flotte, licences, dédouanement en attente, litiges, partages externes sensibles, conservation échue. Détection quotidienne et à la demande sur les données réelles (métadonnées de date et de montant, circuits, validations, partages, demandes). Score = probabilité × impact, seuils réglables, exposition en euros, risque résiduel, plan de traitement (responsable, échéance, mesures), historique, carte des risques 5×5, courbe sur 90 jours. Un risque se ferme seul quand plus rien n'est détecté. Les documents cités dans la preuve respectent les droits du lecteur ; la probabilité d'un risque détecté suit l'analyse. Accès : `risk:read` (tous), `risk:manage` (administrateur de service, gestionnaire documentaire), `risk:administer` (administrateur).
- **Moteur RAG configurable** (Pilote → Moteur RAG, migration 0043, voir `docs/RAG_ENGINE.md`) : couche ajoutée à l'existant, désactivée par défaut ; désactivée, l'application fonctionne exactement comme avant. Registre de fournisseurs (OpenAI, Anthropic, Azure OpenAI, Gemini, Ollama, compatible OpenAI) avec clés chiffrées, test de connexion, fournisseur par défaut et secours journalisé. Embeddings réglés à part (modèle, dimensions vérifiées, lots, entrée maximale, stratégie) ; un changement de modèle lance une réindexation contrôlée dans un nouvel espace vectoriel, sans mélange. Réglages de recherche : taille et chevauchement des passages, top-K, seuil, hybride, reclassement, contexte maximal, métadonnées, citations. Supervision : indexation, requêtes, tokens, coût estimé, latence, bascules, erreurs, sans contenu de document. L'administrateur d'une organisation peut se retirer du moteur ou ajuster les réglages permis. Lina et `POST /rag/query` passent par le moteur quand il est actif ; droits documentaires et isolation respectés.
- **OCR paramétrable par le Pilote** (Pilote → OCR des documents, sans migration) : tous les documents entrants sont océrisés automatiquement (réglage « OCR automatique », activé par défaut ; désactivé, les droits par module et par type s'appliquent à nouveau). Moteur par défaut : Tesseract, inclus et gratuit, exécuté sur nos serveurs. Le Pilote peut changer le moteur de la plateforme ou d'une organisation : OCR.space (offre gratuite de 25 000 requêtes par mois, 1 Mo par fichier, page recompressée automatiquement), Azure AI Document Intelligence (modèle Read, 500 pages gratuites par mois), Google Cloud Vision (1 000 pages gratuites par mois) ou une API HTTPS personnalisée (chemin JSON du texte, réseaux privés refusés). Clé chiffrée et jamais réaffichée. Test obligatoire sur une image de contrôle avant enregistrement. Secours Tesseract journalisé en cas d'échec du fournisseur, et page marquée « tesseract_fallback ». Pages océrisées comptées par mois et par moteur, pour surveiller les quotas gratuits.
- **Formulaires et données, suite** : Partages externes (indicateurs, onglets par statut, recherche, avatars, badges de risque, journal en frise), Intégrations (indicateurs, onglets connecteurs / clés API / webhooks, tuiles par type de connecteur, fenêtre de connecteur en sections), Services (liste et en-tête modernisés, membres avec avatars, socles en cartes), concepteur de types (recherche, sections, champs en cartes avec icône de type et options en pastilles, barre d'enregistrement fixe). Toutes les confirmations natives du navigateur sont remplacées par une fenêtre de confirmation de l'application.
- **Correctif de fiabilité** : la session de base de données est désormais validée *avant* l'envoi de la réponse (`Depends(get_db, scope="function")`, FastAPI 0.162). Un client qui utilisait aussitôt un jeton tout juste émis, ou un élément tout juste créé, pouvait tomber sur une transaction non encore validée : c'était la cause du « session revoked » intermittent dans les tests de bout en bout et des listes parfois non rafraîchies.
- **Poste de traitement et modes Traitement / Configuration** (sans migration) : chaque profil qui a des droits d'administration voit dans l'en-tête une bascule « Traitement | Configuration ». En Traitement, le menu ne montre que le travail quotidien (poste de traitement, documents, validation, tâches, classeurs, demandes, signatures, partages, annonces, intelligence) ; en Configuration, seulement le paramétrage (modèle documentaire, accès & organisation, connexions & intelligence, contrôle), avec un bandeau rappelant que les changements s'appliquent à toute l'organisation. Le mode suit l'adresse (`/admin/*` = configuration) ; un profil sans droit de configuration ne voit pas la bascule. Le **poste de traitement** (`/workspace`), inspiré d'OnBase et M-Files, est en trois volets : à gauche les corbeilles (mes tâches, à valider, à traiter, mes documents, extraits par moi, tous), les **files de workflow** (une par état, avec compteurs et nombre assigné à moi) et les vues enregistrées ; au centre la liste filtrable (recherche, type, statut) avec l'**état du workflow** de chaque document (couleur, assignés, échéance, retard) ; à droite la fiche du document : propriétés et métadonnées, workflow avec les transitions possibles (les files se mettent à jour aussitôt), **droits d'accès** (mes droits, propriétaire, rôles et groupes qui voient ce type, partages externes actifs, gel juridique, extraction, restriction de service) et historique. API `GET /workspace/queues`, `/workspace/queues/documents`, `/workspace/baskets/{my_tasks|checked_out}/documents`, `POST /workspace/states`, `GET /workspace/documents/{id}/access`, toutes filtrées par la matrice d'accès et le service actif.
- **Paramètres** modernisés : en-tête de profil, aperçu des thèmes, jauge de robustesse du mot de passe, tuiles d'état des services.
- **Supabase** : révision 0043. Migrations 0035 à 0041 appliquées le 24/12/2026 (`supabase/migrations/20261224000100_smartged_demo_sso_users_announcements.sql`), 0042 « risques » et 0043 « moteur RAG » le 25/12/2026 (`supabase/migrations/20261225000100_smartged_risks_rag.sql`). 100 tables, RLS forcée sur toutes les tables d'organisation, droits `smartged_app` accordés, advisors sécurité sans alerte.

## Tests

- Correctifs trouvés par les tests de bout en bout : dépendance `packaging` manquante (le dépôt de documents aurait échoué dans l'image Docker) ; déconnexion de toutes les sessions lors de deux rafraîchissements simultanés.

- Backend : **177/177** sur PostgreSQL réel (25/12/2026) ; Playwright : **11 parcours** dont le poste de traitement
- Ancien total : 147/147 sur PostgreSQL réel (dont agents IA, gestion de projet, connecteurs cloud et SFTP, multiservices, certification, signature, aperçus, streaming)
- Frontend : **20** tests unitaires (Vitest) et **8 parcours Playwright** exécutés en CI sur la pile complète (connexion, langue, documents, signature externe, services, projets Kanban, mobile)
- Ancien total backend (v0.9) : 103/103 (workflows, partage, intégrations, Pilote, licences/support, matrice d'accès & Victor, nommage, designer & règles, reporting, motifs/relances/demandes/e-mail, collaboration & logs)
- Ancien total backend : 27/27 (`pytest`) sur PostgreSQL réel — dont 7 tests d'isolation inter-tenant (lecture, écriture, RLS sans filtre applicatif, en-tête forgé, audit immuable).
- `tsc` strict sans erreur, build de production OK.
- Parcours v0.9 vérifié dans Chrome headless (25 écrans : accueil, mise en attente avec motif, panneau flottant, discussion, e-mail, filtre « Refusés ou en attente », reporting, designer d'états, classeurs, côte à côte, logs, licences, règles, intégrations, groupes, Victor, support, console Pilote) : aucune erreur console.
- Parcours bout-en-bout vérifié dans Chrome headless avec worker Celery réel : connexion → dépôt de 3 fichiers (PDF texte, PDF scanné, texte) → OCR → recherche sur le texte du PDF scanné → saisie et validation des métadonnées → publication. Aucune erreur console.
- Découpage vérifié dans Chrome headless : lot de 7 pages (2 factures, 1 bon de commande, 1 contrat, 1 page blanche) → 4 documents proposés, appliqués, puis classés par le pipeline.
- Lina vérifiée dans Chrome headless : ajout d'un modèle d'embeddings, réindexation (100 % vectorisé), recherche globale hybride, question → réponse avec 2 sources cliquables.
- Lint `ruff` : OK.
- CI GitHub Actions verte sur `main` et `dev` : tests backend exécutés avec un rôle PostgreSQL **non superutilisateur** (la RLS est donc réellement appliquée), front (tsc, Vitest, build), puis publication des images `documind-api` et `documind-web` sur GHCR (tags `main`, `dev`, SHA).

## Problèmes connus / limites

- **Supabase à jour** (projet `gfndyqtkvfcdmnpugwdk`, révision 0043, 100 tables, pgvector dans le schéma `extensions`). Isolation vérifiée en tant que `smartged_app`, advisors sécurité sans alerte. Reste à activer le login de `smartged_app` avec votre mot de passe et à brancher l'API dessus.
- Les vues partagées ne mémorisent pas encore la sélection de colonnes du tableau.
- **IA testée sans vraie clé** : adaptateurs vérifiés sur les formats de réponse officiels (transport HTTP simulé) et parcours navigateur avec un LLM local de test. Un essai avec une clé réelle reste à faire.
- Recherche vectorielle exacte (pas d'index HNSW) : adaptée jusqu'à quelques centaines de milliers de passages par organisation ; un index par dimension sera ajouté au besoin.
- Partage externe : sans SMTP, le lien est affiché à l'auteur pour envoi manuel (jamais « envoyé » à tort). En lecture seule, le visualiseur PDF du navigateur reste techniquement capable d'imprimer.
- Découpage : PDF uniquement (pas les TIFF multipages). La détection IA lit un extrait de chaque page (900 caractères), pas la page entière.
- Agents IA et analyse de projet testés avec un LLM local de test (pas encore avec une vraie clé).
- Gantt : dates de début déduites (échéance − estimation) quand elles ne sont pas saisies ; pas de chemin critique calculé.
- Pas de tarifs IA préremplis : à saisir par le Super Admin (sinon 1 crédit / 1 000 tokens).

- Pas encore de SSO (Entra ID, SAML) ni MFA (bloc sécurité, en dernier).
- Traduction anglaise : écrans principaux et parcours publics ; les écrans d'administration avancée (designers, Pilote, IA) restent en français.
- Certification : nécessite une clé Azure Key Vault (EC P-256) et une URL publique en HTTPS.
- Multiservices : connecteurs et règles d'événements créent dans l'espace commun ; l'installation des socles crée types, rôles et groupes, les champs détaillés et workflows restent à compléter dans les designers.
- Le rate limiter retombe en mémoire si Redis est indisponible (à proscrire en production).
- Les quotas de crédits IA sont initialisés mais pas encore consommés (phase 7, module Crédits).
- Permissions au niveau dossier/document (ACL fines) : modèle prévu, non implémenté (phase 2.5).

## Décisions techniques

- **ADR-007** Les attributs d'objets métier réutilisent `metadata_definitions` (un champ appartient soit à un type documentaire, soit à un type d'objet — contrainte `single_owner`) : un seul moteur de validation et un seul designer.
- **ADR-008** Convention d'alimentation : même nom technique, ou `{code_type}_name` / `{code_type}_code` ; jamais d'écrasement sans `overwrite`, valeurs marquées `source = object` et toujours soumises à validation humaine.
- **ADR-010** Adaptateurs IA en HTTP brut (httpx) plutôt que SDK : moteur neutre vis-à-vis des fournisseurs, testable sur les formats réels.
- **ADR-011** Prompts plateforme partagés (`tenant_id` NULL, lisibles par tous via RLS) + surcharges par organisation ; publication conditionnée à un test réussi.
- **ADR-012** Un découpage n'est jamais appliqué sans validation humaine, sauf si l'organisation fixe `splitting.auto_apply_threshold`. Le lot d'origine est archivé, jamais supprimé ; les enfants réutilisent son OCR.
- **ADR-013** Toute récupération (recherche, Lina) passe par `visible_documents()` : point unique où brancher les ACL dossier/document. Sans passage pertinent, Lina répond « rien trouvé » sans appeler le modèle.
- **ADR-014** Colonne vectorielle sans dimension fixe + `embedding_model` par passage : chaque organisation choisit son modèle ; un changement de modèle impose une réindexation.
- **ADR-015** Signature (consentement d'une personne, eIDAS SES) et certification (cachet de l'organisation via Key Vault) sont deux mécanismes distincts, présentés ensemble dans l'onglet « Signature » de la visionneuse.
- **ADR-016** Le contexte de service est explicite (en-tête `X-Service-ID` contrôlé : service actif et utilisateur affecté) ; sans en-tête, seul l'espace commun est visible. Les partages publics mémorisent leur service et n'exposent jamais davantage.
- **ADR-018** Rotation des jetons de rafraîchissement avec délai de grâce de 30 s : une réutilisation immédiate (deux onglets, rechargement) est refusée sans déconnexion ; au-delà, elle est traitée comme un vol et révoque toutes les sessions.
- **ADR-017** Traduction : le texte français sert de clé, l'anglais retombe sur le français si une entrée manque ; changer de langue recharge la page.
- **ADR-019** Un agent IA ne modifie jamais rien seul : les outils qui écrivent produisent une action en attente que l'utilisateur confirme ; chaque outil est filtré par les permissions de l'utilisateur et les modules de l'organisation.
- **ADR-020** Aucun mot de passe par défaut dans le code : le compte Pilote initial vient de l'environnement (mot de passe fort généré sur le serveur), en local il est créé avec changement obligatoire à la première connexion.
- **ADR-021** R2 ne s'applique qu'aux nouveaux documents : chaque document garde son stockage, aucun fichier n'est déplacé ; les clés d'objet sont recalculées depuis les entités vérifiées, jamais acceptées du client.
- **ADR-022** La vue Pilote d'une organisation est un jeton dédié en lecture seule (méthodes non GET refusées par l'API), sans renouvellement, tracé dans l'audit de l'organisation.
- **ADR-009** Sur Supabase, schéma `smartged` non exposé à PostgREST et rôle `smartged_app` NOBYPASSRLS ; `postgres` réservé aux migrations.

- **ADR-001** Monolithe modulaire FastAPI (pas de microservices prématurés).
- **ADR-002** Double isolation tenant : filtres applicatifs + RLS PostgreSQL forcée ; bypass uniquement pour les opérations plateforme, jamais piloté par l'entrée utilisateur.
- **ADR-003** Identité globale (`users`) + appartenances (`user_tenants`) : un utilisateur peut appartenir à plusieurs organisations.
- **ADR-004** Recherche plein texte via colonne `tsvector` générée (config `simple`, multilingue) ; pgvector pour la phase 4.
- **ADR-005** Pipeline à étapes persistées (`processing_jobs`) uniques par (document, version, étape) pour l'idempotence.
- **ADR-006** Aucune simulation : une capacité absente est enregistrée `not_configured`.

## Prochaines étapes

1. Mise en production : le kit est prêt (`docker-compose.prod.yml`, Caddy HTTPS, `deploy/*.sh`, images GHCR publiées par la CI, workflow « Deploy » SSH, guide `docs/DEPLOYMENT.md`). Reste côté client : activer le login de `smartged_app` sur Supabase, choisir le serveur et le domaine, renseigner SMTP et clé IA.
2. Calibrer l'IA (classification, extraction, Victor) sur des documents réels.
3. ACL au niveau dossier / document ; SSO (Entra ID, SAML) et MFA.
4. Index vectoriel HNSW au-delà de quelques centaines de milliers de passages.
5. Essayer agents et gestion de projet avec une vraie clé IA ; chemin critique et nivellement des ressources.
6. Traduction anglaise des écrans d'administration.
