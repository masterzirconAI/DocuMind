"""Builds the public, crawler-readable pages of Filewit AI (static HTML, no JavaScript needed) into frontend/public.

Run:  python scripts/build_public_site.py   (then commit frontend/public). Vercel serves them through explicit rewrites in
frontend/vercel.json: /ged-intelligente -> /ged-intelligente.html (add a rewrite when adding a page). The application itself (login, workspace) is untouched.
"""
from __future__ import annotations

import api_docs_page
import features_page
import html
import json
from datetime import date
from pathlib import Path

SITE = "https://filewitai.zirconai.fr"
OUT = Path(__file__).resolve().parents[1] / "frontend" / "public"
TODAY = date.today().isoformat()
BRAND = "Filewit AI"

NAV = [("fonctionnalites", "Fonctionnalités"), ("ocr-rapide", "OCR gratuit"), ("ged-intelligente", "GED intelligente"), ("ocr-extraction", "OCR"), ("ia-documentaire", "IA documentaire"),
       ("securite-rgpd", "Sécurité"), ("tarifs", "Tarifs"), ("faq", "FAQ")]
METIERS = [("ged-cabinet-comptable", "Cabinets comptables"), ("ged-ressources-humaines", "Ressources humaines"),
           ("ged-transport-logistique", "Transport & logistique"), ("ged-pme", "PME")]

# Each page: slug, title (<title>), h1, description (meta), lead (first paragraph = citable definition), sections, faq
PAGES: list[dict] = [
    {
        "slug": "ocr-rapide",
        "title": "OCR gratuit en ligne et rapide pour PME — Filewit AI",
        "h1": "OCR rapide et gratuit : transformez un scan en texte en quelques secondes",
        "description": "Essayez l'OCR gratuit en ligne de Filewit AI : déposez un PDF scanné ou une photo de document, récupérez le texte en quelques secondes, sans inscription. Puis classez et retrouvez automatiquement tous vos documents.",
        "lead": "Déposez une facture scannée, un contrat en PDF ou une photo de document : l'OCR de Filewit AI vous rend le texte en quelques secondes, gratuitement et sans inscription. Votre fichier n'est pas conservé.",
        "tool": True,
        "sections": [
            ("Pourquoi les PME passent à l'OCR", [
                ["Fini la ressaisie : le texte des factures, devis et contrats scannés devient copiable et recherchable.",
                 "Retrouver un document en tapant un mot qu'il contient, même s'il s'agit d'un scan.",
                 "Moins d'erreurs de saisie : montants, numéros et dates sont lus directement sur le document.",
                 "Démarrage immédiat : pas d'installation, pas de logiciel à acheter."]]),
            ("Et quand vous avez beaucoup de documents", [
                "L'essai lit un document à la fois. Avec Filewit AI, chaque document qui arrive (e-mail, scanner, dossier partagé, SharePoint, Google Drive…) est océrisé automatiquement, reconnu (facture, contrat, bulletin…), décrit par ses informations clés (fournisseur, montant, échéance) et rangé au bon endroit. Vous le retrouvez ensuite par une simple question.",
                ["Démo complète gratuite pendant 3 jours, sans carte bancaire.",
                 "Données hébergées en Europe, accès protégés, journal de toutes les actions."]]),
        ],
        "faq": [
            ("L'OCR en ligne est-il vraiment gratuit ?", "Oui, l'essai est gratuit et sans inscription, pour un document à la fois (image ou PDF de 4 Mo au plus, deux premières pages lues)."),
            ("Mon document est-il conservé ?", "Non. Le fichier est lu dans un dossier temporaire, le texte vous est renvoyé, puis le fichier est supprimé."),
            ("Quels formats sont acceptés ?", "PDF (y compris scanné), JPEG, PNG et TIFF. Les PDF qui contiennent déjà du texte sont lus directement, sans OCR."),
            ("Combien de temps faut-il ?", "Quelques secondes par page en général ; le temps réel de lecture est affiché sous le résultat."),
            ("Et pour traiter tous mes documents ?", "Créez la démo gratuite de 3 jours : l'OCR s'applique alors automatiquement à chaque document reçu, avec classement et extraction des informations par l'IA."),
        ],
    },
    {
        "slug": "ged-intelligente",
        "title": "GED intelligente avec IA et OCR — Filewit AI",
        "h1": "La GED intelligente qui classe, lit et retrouve vos documents",
        "description": "Filewit AI est une GED intelligente française : OCR automatique, classement et extraction des métadonnées par IA, recherche en langage naturel, workflows et signature électronique.",
        "lead": "Filewit AI est une GED intelligente (gestion électronique des documents) conçue en France : chaque document reçu est océrisé, classé dans le bon type et décrit par ses métadonnées grâce à l'intelligence artificielle, puis retrouvé en quelques secondes par une recherche plein texte ou une question posée en langage naturel.",
        "sections": [
            ("Ce que fait une GED intelligente", [
                "Une GED classique stocke des fichiers dans des dossiers. Une GED intelligente comprend leur contenu : elle reconnaît une facture, un contrat ou un bulletin de paie, en extrait les informations utiles (fournisseur, montant, échéance, salarié…) et les rend exploitables.",
                ["Dépôt par glisser-déposer, par e-mail, depuis un scanner ou un connecteur (OneDrive, SharePoint, Google Drive, S3, Azure Blob, SFTP, boîte mail).",
                 "OCR automatique de tous les documents entrants, y compris les PDF scannés et les images.",
                 "Classement automatique dans le bon type de document, avec un seuil de confiance et une validation humaine quand l'IA hésite.",
                 "Extraction des métadonnées, chacune avec sa page et son extrait source pour vérification.",
                 "Recherche plein texte et recherche par le sens (sémantique), filtres et vues enregistrées."]]),
            ("Organisation et contrôle", [
                ["Types de documents et métadonnées configurables (Metadata Designer), règles de nommage, classeurs automatiques.",
                 "Versions, extraction / réintégration (check-out / check-in), corbeille et restauration.",
                 "Workflows de validation à états, tâches, relances et escalade.",
                 "Droits d'accès par rôle, par groupe et par type de document, journal d'audit infalsifiable.",
                 "Conservation et échéances : durées de conservation par type, rappels avant échéance, blocage juridique."]]),
            ("Un poste de traitement inspiré des grandes GED", [
                "Le poste de traitement regroupe en un écran les corbeilles (mes tâches, à valider, à traiter), les files de workflow, la fiche du document avec ses métadonnées, son état dans le circuit et ses droits d'accès. Les habitués d'OnBase ou de M-Files y retrouvent leurs repères, avec l'IA en plus."]),
        ],
        "faq": [
            ("Qu'est-ce qu'une GED intelligente ?", "C'est une gestion électronique des documents qui utilise l'OCR et l'intelligence artificielle pour lire les documents, les classer, en extraire les informations clés et permettre de les retrouver par une simple question."),
            ("Filewit AI remplace-t-il nos dossiers partagés ?", "Oui. Les documents sont centralisés, versionnés, recherchables et protégés par des droits d'accès, au lieu d'être dispersés dans des dossiers et des boîtes mail."),
        ],
    },
    {
        "slug": "ocr-extraction",
        "title": "OCR et extraction automatique des documents — Filewit AI",
        "h1": "OCR automatique et extraction des données de vos documents",
        "description": "OCR de tous les documents entrants (PDF scannés, images, TIFF), extraction des métadonnées par IA avec page et texte source, contrôle des doublons par empreinte SHA-256.",
        "lead": "Dans Filewit AI, chaque document entrant passe par l'OCR (reconnaissance optique de caractères) : le texte des PDF scannés, des images et des TIFF multipages devient lisible, recherchable et exploitable par l'IA, sans aucune manipulation.",
        "sections": [
            ("Un OCR qui fonctionne dès le premier jour", [
                ["Moteur Tesseract inclus, en français et en anglais, exécuté sur nos serveurs.",
                 "Moteurs alternatifs au choix : Azure AI Document Intelligence, Google Cloud Vision, OCR.space ou une API personnalisée.",
                 "Position de chaque mot et niveau de confiance conservés, pour surligner la source d'une donnée.",
                 "Secours automatique sur Tesseract si un fournisseur externe ne répond pas."]]),
            ("Extraction des métadonnées par l'IA", [
                "Après l'OCR, l'IA identifie le type de document et remplit ses métadonnées : numéro et montant d'une facture, parties et dates d'un contrat, salarié et période d'un bulletin. Chaque valeur indique sa page et son extrait source ; les champs sensibles ou financiers peuvent exiger une validation humaine.",
                "Si l'OCR trouve des informations qui ne sont pas encore configurées, Filewit AI le signale (« 34 métadonnées trouvées, 22 déjà configurées ») et propose de les ajouter au type de document."]),
            ("Doublons, découpage et tableaux", [
                ["Empreinte SHA-256 de chaque fichier et du contenu océrisé : un document déjà présent est signalé avant import.",
                 "Découpage des lots scannés : un PDF de plusieurs factures est séparé en documents distincts après revue page par page.",
                 "Lecture des fichiers Excel : détection des colonnes et import des lignes vers les référentiels (fournisseurs, clients…)."]]),
        ],
        "faq": [
            ("Quels formats sont océrisés ?", "Les PDF scannés, les images (JPEG, PNG) et les TIFF multipages. Les PDF qui contiennent déjà du texte sont lus directement, sans OCR."),
            ("L'OCR est-il inclus ?", "Oui, le moteur Tesseract est inclus. Les moteurs cloud (Azure, Google, OCR.space) sont optionnels et utilisent les clés de l'organisation."),
        ],
    },
    {
        "slug": "ia-documentaire",
        "title": "IA documentaire : assistant, agents et rédaction — Filewit AI",
        "h1": "Une IA qui travaille sur vos documents, dans vos droits",
        "description": "Assistants IA Lina et Victor : réponses sourcées sur vos documents (RAG), orchestration de tâches, agents spécialisés, rédaction de documents avec vos modèles, traduction automatique.",
        "lead": "Filewit AI intègre des assistants d'intelligence artificielle qui répondent à partir de vos propres documents, avec leurs sources, et réalisent des tâches pour vous, toujours dans la limite des droits de l'utilisateur.",
        "sections": [
            ("Lina : poser une question à ses documents", [
                "Lina répond aux questions en s'appuyant uniquement sur les documents accessibles à l'utilisateur (recherche augmentée, RAG) et cite ses sources, page par page. Sans passage pertinent, elle répond qu'elle n'a rien trouvé plutôt que d'inventer."]),
            ("Victor : l'orchestrateur", [
                ["Accessible depuis chaque écran (« Lancer Victor ») : rechercher, résumer, compter, préparer un rapport, lancer un workflow.",
                 "Délégation de tâches à l'IA, par l'administrateur ou l'utilisateur, avec historique complet des traitements.",
                 "Agents spécialisés (expert documentaire, chef de projet, analyste…) qui échangent entre eux, sous la supervision de Victor.",
                 "Toute action qui modifie des données attend la confirmation de l'utilisateur."]]),
            ("Rédaction, traduction et règles", [
                ["Rédaction assistée : Victor rédige un document à partir de consignes, avec le modèle (charte) du type de document ; l'utilisateur relit, puis le document est créé avec ses métadonnées.",
                 "Traduction automatique ou à la demande, en conservant l'original.",
                 "Règles et gestionnaires d'événements décrits en langage naturel, convertis en règles vérifiées."]]),
            ("Modèles d'IA ouverts", [
                "Filewit AI fonctionne avec plusieurs fournisseurs (Anthropic Claude, OpenAI, Azure OpenAI, Google Gemini, OpenRouter, modèles compatibles OpenAI ou locaux), avec bascule automatique, suivi de la consommation et quotas par organisation."]),
        ],
        "faq": [
            ("L'IA peut-elle voir des documents auxquels je n'ai pas accès ?", "Non. Chaque recherche et chaque réponse passent par les droits de l'utilisateur ; les assistants n'utilisent que les documents qu'il peut ouvrir."),
            ("Les réponses sont-elles vérifiables ?", "Oui, Lina cite les documents et les pages utilisés. Les valeurs extraites par l'IA indiquent leur extrait source."),
        ],
    },
    {
        "slug": "securite-rgpd",
        "title": "Sécurité, RGPD et hébergement en Europe — Filewit AI",
        "h1": "Sécurité et confidentialité par conception",
        "description": "Isolation stricte entre organisations (RLS PostgreSQL), chiffrement des secrets, audit infalsifiable, droits fins, données hébergées en Europe, protection anti-OCR et empreinte des copies.",
        "lead": "Filewit AI isole chaque organisation au niveau de la base de données, trace chaque action dans un journal infalsifiable et héberge ses données en Europe, dans le respect du RGPD.",
        "sections": [
            ("Isolation et contrôle d'accès", [
                ["Isolation multi-organisation double : filtres applicatifs et Row Level Security PostgreSQL forcée.",
                 "Rôles, groupes de sécurité, matrice d'accès par type de document, droit de téléchargement par rôle.",
                 "Connexion Google ou Microsoft (SSO) par organisation, verrouillage après échecs répétés.",
                 "Mots de passe hachés en Argon2id, secrets (clés IA, stockage, e-mail) chiffrés et jamais réaffichés."]]),
            ("Traçabilité", [
                ["Journal d'audit en ajout seul, chaîné par hachage, avec vérification d'intégrité et export.",
                 "Historique métier et historique technique de chaque document.",
                 "Partages externes avec expiration, mot de passe, lecture seule et journal d'accès."]]),
            ("Protection des documents sensibles", [
                "Pour les types de documents protégés, les copies téléchargées ou partagées sont rendues difficiles à océriser et portent une empreinte invisible qui identifie le téléchargement d'origine en cas de fuite. Aucune technique n'empêche totalement une lecture humaine ou une ressaisie : cette protection freine l'extraction automatique et permet de remonter à la source.",
                "Signature électronique simple (eIDAS SES) avec preuves, et certification des documents par l'organisation."]),
        ],
        "faq": [
            ("Où sont hébergées les données ?", "La base de données est hébergée en Europe (Irlande) ; l'organisation peut aussi choisir son propre stockage de fichiers (Cloudflare R2, Amazon S3, Azure Blob ou Azure Files)."),
            ("Une organisation peut-elle voir les données d'une autre ?", "Non. L'isolation est appliquée par la base de données elle-même, en plus des contrôles applicatifs."),
        ],
    },
    {
        "slug": "tarifs",
        "title": "Tarifs et démo gratuite — Filewit AI",
        "h1": "Tarifs adaptés à votre organisation",
        "description": "Démo gratuite de 3 jours sans engagement, offres par organisation et par module, licences par utilisateur. Demandez votre accès à Filewit AI.",
        "lead": "Filewit AI se découvre gratuitement pendant 3 jours, sans engagement ; les offres sont ensuite composées selon le nombre d'utilisateurs et les modules choisis (IA, workflows, signature, connecteurs…).",
        "sections": [
            ("Comment sont construites les offres", [
                ["Un plan par organisation, avec ses quotas (utilisateurs, stockage, crédits IA).",
                 "Des modules activables à la carte, facturés par utilisateur ou par organisation.",
                 "Des licences supplémentaires à tout moment, validées par l'administrateur.",
                 "L'OCR Tesseract et les modèles d'IA gratuits via OpenRouter sont utilisables sans surcoût d'IA."]]),
            ("Démarrer", [
                "Créez une démo gratuite de 3 jours depuis la page de connexion : votre organisation et votre compte administrateur sont prêts en une minute. Les offres en vigueur sont publiées sur la page de présentation de la plateforme."]),
        ],
        "faq": [
            ("La démo est-elle vraiment gratuite ?", "Oui, 3 jours sans engagement et sans carte bancaire. À l'issue, la démo peut être prolongée ou convertie en abonnement."),
        ],
    },
    {
        "slug": "faq",
        "title": "Questions fréquentes sur la GED intelligente — Filewit AI",
        "h1": "Questions fréquentes",
        "description": "Réponses aux questions sur Filewit AI : GED intelligente, OCR, IA, sécurité, hébergement, connecteurs, workflows, signature électronique et démo gratuite.",
        "lead": "Filewit AI est une GED intelligente française : voici les réponses aux questions les plus fréquentes sur son fonctionnement, sa sécurité et sa mise en place.",
        "sections": [],
        "faq": [
            ("Qu'est-ce que Filewit AI ?", "Une plateforme SaaS de gestion électronique des documents (GED) qui utilise l'OCR et l'intelligence artificielle pour classer, décrire, rechercher et faire circuler les documents d'une organisation."),
            ("Qu'est-ce qu'une GED ?", "La gestion électronique des documents regroupe le dépôt, le classement, la recherche, le partage, la validation et la conservation des documents d'une organisation sous forme numérique."),
            ("Quelle différence entre une GED et une GED intelligente ?", "Une GED intelligente lit le contenu des documents (OCR), les classe et en extrait les données automatiquement avec l'IA, et permet de les interroger en langage naturel."),
            ("Filewit AI fait-il de l'OCR ?", "Oui, tous les documents entrants sont océrisés automatiquement (PDF scannés, images, TIFF), avec le moteur Tesseract inclus ou un moteur cloud au choix."),
            ("Quels connecteurs sont disponibles ?", "Boîte e-mail (IMAP, Outlook), SharePoint (bibliothèques et listes), OneDrive, Google Drive, Amazon S3, Azure Blob, SFTP, dossier surveillé, API HTTP, avec import planifié."),
            ("Y a-t-il des workflows de validation ?", "Oui : circuits à états dessinés graphiquement, droits par transition, commentaires obligatoires, relances, escalade, et assignation à un humain ou à un assistant IA."),
            ("La signature électronique est-elle incluse ?", "Oui, une signature électronique simple (eIDAS SES) avec signataires internes ou externes, ordre de signature, preuves et certificat."),
            ("Les données sont-elles en Europe ?", "Oui, la base de données est hébergée en Europe et la plateforme est conçue pour le RGPD."),
            ("Peut-on essayer gratuitement ?", "Oui, une démo gratuite de 3 jours se crée en une minute depuis la page de connexion."),
            ("Pour quels métiers ?", "Toute organisation, avec des socles prêts à l'emploi pour les PME (administration et finance), les cabinets comptables, les ressources humaines et le transport / transit."),
        ],
    },
    {
        "slug": "ged-cabinet-comptable",
        "title": "GED pour cabinet comptable : OCR et IA — Filewit AI",
        "h1": "GED pour cabinet comptable",
        "description": "GED intelligente pour experts-comptables : collecte des pièces par e-mail, OCR et extraction automatique des factures, dossiers par client, échéances fiscales et partage sécurisé.",
        "lead": "Pour un cabinet comptable, Filewit AI collecte les pièces des clients, les océrise, reconnaît factures et relevés, en extrait montants et dates, et les range automatiquement dans le dossier du bon client.",
        "sections": [
            ("Ce que le socle « Cabinet comptable » apporte", [
                ["Types prêts : factures d'achat et de vente, relevés bancaires, liasses, déclarations, lettres de mission.",
                 "Référentiel clients relié aux documents, avec remplissage automatique des métadonnées.",
                 "Collecte par boîte e-mail dédiée avec expéditeurs autorisés et pré-classement.",
                 "Suivi des échéances fiscales et alertes, détection des doublons de factures.",
                 "Espace de partage sécurisé avec chaque client (lien, mot de passe, expiration)."]]),
        ],
        "faq": [("Les factures sont-elles lues automatiquement ?", "Oui : OCR, reconnaissance du type et extraction du fournisseur, du numéro, des montants HT/TVA/TTC et de l'échéance, avec validation humaine si besoin.")],
    },
    {
        "slug": "ged-ressources-humaines",
        "title": "GED RH : dossiers du personnel dématérialisés — Filewit AI",
        "h1": "GED pour les ressources humaines",
        "description": "Dossier du personnel numérique : contrats, avenants, bulletins de paie, visites médicales, titres de séjour, échéances et droits d'accès stricts.",
        "lead": "Filewit AI dématérialise le dossier du personnel : contrats, avenants, bulletins de paie et justificatifs sont classés par salarié, protégés par des droits stricts et suivis avec leurs échéances.",
        "sections": [
            ("Ce que le socle « RH, paie, formation » apporte", [
                ["Types prêts : contrats, avenants, bulletins, attestations, formations, visites médicales.",
                 "Alertes sur les fins de CDD, titres de séjour, visites médicales et habilitations.",
                 "Accès restreint par groupe de sécurité, journal de consultation.",
                 "Workflows de validation (embauche, avenant, départ) et signature électronique."]]),
        ],
        "faq": [("Qui peut voir un dossier salarié ?", "Seuls les rôles et groupes autorisés sur ce type de document ; chaque consultation est tracée.")],
    },
    {
        "slug": "ged-transport-logistique",
        "title": "GED transport, transit et logistique — Filewit AI",
        "h1": "GED pour le transport, le transit et la logistique",
        "description": "Gestion documentaire pour transitaires et transporteurs : dossiers d'expédition, documents douaniers, documents de flotte, échéances et litiges.",
        "lead": "Pour les transitaires et transporteurs, Filewit AI rassemble les documents de chaque expédition, suit les dédouanements en attente et les échéances de la flotte, et retrouve n'importe quelle pièce en quelques secondes.",
        "sections": [
            ("Ce que le socle « Transit, transport » apporte", [
                ["Types prêts : connaissements, déclarations en douane, factures transport, documents de véhicules et de chauffeurs.",
                 "Rattachement de chaque pièce au dossier d'expédition et au client.",
                 "Alertes sur les dédouanements en attente, documents de flotte expirés et litiges ouverts.",
                 "Import automatique depuis la boîte mail des opérations."]]),
        ],
        "faq": [("Peut-on retrouver tous les documents d'une expédition ?", "Oui, chaque document est relié à son dossier d'expédition ; la recherche plein texte couvre aussi le contenu océrisé.")],
    },
    {
        "slug": "ged-pme",
        "title": "GED pour PME : simple, intelligente et abordable — Filewit AI",
        "h1": "Une GED intelligente pour les PME",
        "description": "GED pour PME : factures, contrats, devis et documents administratifs classés automatiquement par l'IA, workflows de validation, démo gratuite de 3 jours.",
        "lead": "Filewit AI donne aux PME une GED intelligente prête à l'emploi : factures, contrats, devis et documents administratifs sont océrisés, classés et retrouvés automatiquement, sans projet informatique lourd.",
        "sections": [
            ("Ce que le socle « Administration & finance PME » apporte", [
                ["Types prêts : factures fournisseurs et clients, devis, bons de commande, contrats, documents administratifs.",
                 "Circuit de validation des factures, relances et suivi des échéances de paiement.",
                 "Détection des factures échues et des doublons, risques estimés en euros.",
                 "Mise en route en une minute avec la démo gratuite."]]),
        ],
        "faq": [("Faut-il un informaticien pour démarrer ?", "Non : l'organisation, les types de documents et les rôles sont créés automatiquement ; l'administrateur ajuste ensuite selon ses besoins.")],
    },
    {
        "slug": "a-propos",
        "title": "À propos de Filewit AI — GED intelligente française",
        "h1": "À propos de Filewit AI",
        "description": "Filewit AI est une plateforme SaaS française de GED intelligente, éditée par ZirconAI : OCR, IA documentaire, workflows, signature et sécurité multi-organisation.",
        "lead": "Filewit AI est une plateforme SaaS de gestion électronique des documents augmentée par l'intelligence artificielle, éditée par ZirconAI. Elle s'adresse aux PME, aux cabinets et aux services qui veulent que leurs documents travaillent pour eux.",
        "sections": [
            ("En bref", [
                ["Nom : Filewit AI (anciennement DocuMind AI).",
                 "Éditeur : ZirconAI (zirconai.fr).",
                 "Catégorie : GED intelligente / gestion documentaire avec IA, en mode SaaS multi-organisation.",
                 "Fonctions clés : OCR, classement et extraction par IA, recherche sémantique, assistants IA, workflows, signature électronique, conservation, connecteurs.",
                 "Langues de l'interface : français et anglais."]]),
        ],
        "faq": [],
    },
]


CSS = """:root{--ink:#0f172a;--muted:#475569;--line:#e2e8f0;--bg:#f8fafc;--card:#fff;--a1:#2563eb;--a2:#7c3aed}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}body{margin:0;font-family:"IBM Plex Sans",system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--ink);background:var(--bg);line-height:1.65}
a{color:var(--a1)}a:focus-visible{outline:3px solid var(--a2);outline-offset:2px}
.wrap{max-width:1080px;margin:0 auto;padding:0 24px}
.beta-bar{background:linear-gradient(90deg,#7c3aed,#4f46e5,#0284c7);color:#fff;font-size:13px;font-weight:600;text-align:center;padding:6px 12px}
.beta-tag{display:inline-block;margin-left:6px;padding:2px 5px;border-radius:4px;background:#fbbf24;color:#451a03;font-size:10px;font-weight:800;letter-spacing:.06em;vertical-align:middle;transform:rotate(8deg)}
header{background:#0b1220;color:#e2e8f0}header .wrap{display:flex;align-items:center;gap:24px;min-height:64px;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:10px;color:#fff;text-decoration:none;font-weight:600;font-size:1.05rem}.brand img{width:28px;height:28px}
nav{display:flex;gap:14px;flex-wrap:wrap;flex:1}nav a{color:#cbd5e1;text-decoration:none;font-size:.88rem;white-space:nowrap}nav a:hover{color:#fff}
.cta{margin-left:auto;background:linear-gradient(90deg,var(--a1),var(--a2));color:#fff;text-decoration:none;padding:9px 16px;border-radius:8px;font-weight:600;font-size:.92rem}
.hero{background:#0b1220;color:#f1f5f9;padding:56px 0 64px}.hero h1{font-size:clamp(1.9rem,4vw,2.9rem);line-height:1.15;margin:0 0 18px;max-width:22ch;letter-spacing:-.01em}
.hero p{max-width:68ch;color:#cbd5e1;font-size:1.08rem;margin:0}
main{padding:48px 0}section{margin:0 0 40px}h2{font-size:1.45rem;margin:0 0 12px;letter-spacing:-.005em}
main p,main li{max-width:72ch;color:#1e293b}ul{padding-left:1.2em}li{margin:6px 0}
.faq details{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 18px;margin:10px 0;max-width:80ch}
.faq summary{font-weight:600;cursor:pointer}.faq p{margin:10px 0 0}
.metiers{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px;margin-top:12px}
.metiers a{display:block;background:var(--card);border:1px solid var(--line);border-left:4px solid var(--a1);border-radius:8px;padding:14px 16px;text-decoration:none;color:var(--ink);font-weight:600}
.band{background:var(--card);border-top:1px solid var(--line);border-bottom:1px solid var(--line);padding:32px 0}
.band p{margin:0 0 14px}
footer{padding:32px 0;color:var(--muted);font-size:.9rem}footer a{color:var(--muted)}
.tool{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:24px;margin:-80px 0 48px;position:relative;box-shadow:0 10px 30px rgba(15,23,42,.08)}
.drop{display:flex;flex-direction:column;gap:6px;border:2px dashed #94a3b8;border-radius:12px;padding:28px;text-align:center;cursor:pointer;margin:0 0 14px}
.drop span{color:var(--muted);font-size:.92rem}.drop.over{border-color:var(--a1);background:#eff6ff}.drop input{margin:8px auto 0}
.tool button.cta{border:0;cursor:pointer;font:inherit}.status{font-weight:600;min-height:1.6em}
.tool textarea{width:100%;font:inherit;font-size:.93rem;border:1px solid var(--line);border-radius:10px;padding:12px;background:#f8fafc}
.row{display:flex;flex-wrap:wrap;gap:12px;align-items:center;margin-top:12px}.ghost{background:none;border:1px solid var(--line);border-radius:8px;padding:9px 14px;font:inherit;cursor:pointer}
.hero.tooled{padding-bottom:120px}
@media (max-width:720px){header .wrap{gap:10px;padding-top:12px;padding-bottom:12px}nav{order:3;flex-basis:100%;flex-wrap:nowrap;overflow-x:auto;gap:16px;padding-bottom:4px}
.cta{padding:8px 12px;font-size:.85rem}.hero{padding:36px 0 40px}main{padding:32px 0}}
@media (prefers-reduced-motion:reduce){*{scroll-behavior:auto}}
"""


def esc(s: str) -> str:
    return html.escape(s, quote=True)


def render_block(block) -> str:
    if isinstance(block, list):
        return "<ul>" + "".join(f"<li>{esc(x)}</li>" for x in block) + "</ul>"
    return f"<p>{esc(block)}</p>"


def page_html(p: dict) -> str:
    url = f"{SITE}/{p['slug']}"
    nav = "".join(f'<a href="/{s}"{" aria-current=\"page\"" if s == p["slug"] else ""}>{esc(n)}</a>' for s, n in NAV)
    body = (p["custom"]() if callable(p["custom"]) else features_page.body()) if p.get("custom") else "".join(f"<section><h2>{esc(h)}</h2>{''.join(render_block(b) for b in blocks)}</section>" for h, blocks in p["sections"])
    faq_html = ""
    if p["faq"]:
        faq_title = "Les réponses" if p["slug"] == "faq" else "Questions fréquentes"
        faq_html = f"<section class=\"faq\"><h2>{faq_title}</h2>" + "".join(
            f"<details{' open' if i < 3 else ''}><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for i, (q, a) in enumerate(p["faq"])) + "</section>"
    metiers = "<section><h2>Par métier</h2><div class=\"metiers\">" + "".join(
        f'<a href="/{s}">GED — {esc(n)}</a>' for s, n in METIERS if s != p["slug"]) + "</div></section>"
    ld: list[dict] = [
        {"@context": "https://schema.org", "@type": "WebPage", "name": p["title"], "url": url, "description": p["description"],
         "inLanguage": "fr-FR", "dateModified": TODAY, "isPartOf": {"@type": "WebSite", "name": BRAND, "url": SITE},
         "about": {"@type": "SoftwareApplication", "name": BRAND}},
        {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": BRAND, "item": SITE + "/a-propos"},
            {"@type": "ListItem", "position": 2, "name": p["h1"], "item": url}]},
    ]
    if p["faq"]:
        ld.append({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in p["faq"]]})
    if p["slug"] == "fonctionnalites":
        ld += features_page.structured_data()
    if p["slug"] == "a-propos":
        ld.append(SOFTWARE_LD)
        ld.append(ORG_LD)
    return f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(p['title'])}</title>
<meta name="description" content="{esc(p['description'])}">
<link rel="canonical" href="{url}">
<meta name="robots" content="index,follow,max-snippet:-1,max-image-preview:large">
<meta property="og:type" content="website"><meta property="og:locale" content="fr_FR"><meta property="og:site_name" content="{BRAND}">
<meta property="og:title" content="{esc(p['title'])}"><meta property="og:description" content="{esc(p['description'])}">
<meta property="og:url" content="{url}"><meta property="og:image" content="{SITE}/og-image.png">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="/favicon-32.png" type="image/png" sizes="32x32"><link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;600&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/site.css">
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>
</head>
<body>
<div class="beta-bar" role="note">Version bêta — lancement officiel le 1er février 2027</div>
<header><div class="wrap"><a class="brand" href="/a-propos"><img src="/brand/filewit-mark-64.png" alt="" width="32" height="32">{BRAND}<span class="beta-tag">BETA</span></a>
<nav aria-label="Navigation principale">{nav}</nav><a class="cta" href="/login">Essai gratuit 3 jours</a></div></header>
<div class="hero{' tooled' if p.get('tool') else ''}"><div class="wrap"><h1>{esc(p['h1'])}</h1><p>{esc(p['lead'])}</p></div></div>
<main><div class="wrap">{TOOL if p.get("tool") else ""}{body}{faq_html}{"" if p.get("custom") else metiers}</div></main>
<div class="band"><div class="wrap"><p><strong>{BRAND}</strong> est une GED intelligente française : OCR automatique, classement et extraction par IA, recherche en langage naturel, workflows, signature électronique et sécurité multi-organisation.</p>
<a class="cta" href="/login">Créer une démo gratuite</a></div></div>
<footer><div class="wrap">© {date.today().year} ZirconAI — {BRAND}. <a href="/a-propos">À propos</a> · <a href="/faq">FAQ</a> · <a href="/securite-rgpd">Sécurité et RGPD</a> · <a href="/api-rest">API REST</a> · <a href="/llms.txt">llms.txt</a></div></footer>
</body>
</html>
"""


TOOL = """<section class="tool" aria-labelledby="essai"><h2 id="essai">Essayer l'OCR maintenant</h2>
<form id="ocrf"><label class="drop" for="ocrfile"><strong>Choisissez ou glissez un document</strong><span>PDF, JPEG, PNG ou TIFF — 4 Mo au plus, deux premières pages lues</span>
<input id="ocrfile" name="file" type="file" accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,application/pdf,image/*" required></label>
<button type="submit" class="cta">Extraire le texte</button></form>
<p id="ocrs" class="status" role="status" aria-live="polite"></p>
<div id="ocrr" hidden><textarea id="ocrt" readonly rows="12" aria-label="Texte extrait"></textarea>
<div class="row"><button type="button" id="ocrc" class="ghost">Copier le texte</button><a class="cta" href="/login">Classer automatiquement tous mes documents — démo gratuite</a></div></div>
<noscript><p>Activez JavaScript pour utiliser l'essai en ligne, ou créez une démo gratuite.</p></noscript>
<script>
(function(){var f=document.getElementById('ocrf'),i=document.getElementById('ocrfile'),s=document.getElementById('ocrs'),r=document.getElementById('ocrr'),t=document.getElementById('ocrt'),c=document.getElementById('ocrc'),d=f.querySelector('.drop');
['dragover','dragenter'].forEach(function(e){d.addEventListener(e,function(v){v.preventDefault();d.classList.add('over')})});
['dragleave','drop'].forEach(function(e){d.addEventListener(e,function(v){v.preventDefault();d.classList.remove('over')})});
d.addEventListener('drop',function(v){if(v.dataTransfer.files.length){i.files=v.dataTransfer.files;f.requestSubmit()}});
i.addEventListener('change',function(){if(i.files.length)f.requestSubmit()});
f.addEventListener('submit',async function(e){e.preventDefault();if(!i.files.length)return;var file=i.files[0];
if(file.size>4*1024*1024){s.textContent='Fichier trop volumineux : 4 Mo au plus pour l\'essai gratuit.';return}
s.textContent='Lecture en cours…';r.hidden=true;var fd=new FormData();fd.append('file',file);
try{var res=await fetch('/api/v1/public/ocr-try',{method:'POST',body:fd});var j=await res.json();
if(!res.ok){s.textContent=(j.error&&j.error.message)||'Lecture impossible, réessayez.';return}
t.value=j.text||'(aucun texte reconnu)';r.hidden=false;
s.textContent=j.words+' mots lus en '+String(j.seconds).replace('.',',')+' s'+(j.pages_total>j.pages_read?' (essai limité aux '+j.pages_read+' premières pages sur '+j.pages_total+')':'')+'. Votre fichier n\'a pas été conservé.';}
catch(err){s.textContent='Le service ne répond pas pour le moment, réessayez dans un instant.'}});
c.addEventListener('click',function(){t.select();navigator.clipboard&&navigator.clipboard.writeText(t.value);c.textContent='Copié'});})();
</script></section>"""

SOFTWARE_LD = {"@context": "https://schema.org", "@type": "SoftwareApplication", "name": BRAND, "alternateName": ["DocuMind AI", "Filewit"],
               "applicationCategory": "BusinessApplication", "applicationSubCategory": "Gestion électronique des documents (GED)",
               "operatingSystem": "Web", "url": SITE, "inLanguage": ["fr-FR", "en"],
               "description": "GED intelligente française : OCR automatique, classement et extraction des métadonnées par IA, recherche sémantique, assistants IA, workflows, signature électronique.",
               "featureList": ["OCR automatique", "Classification par IA", "Extraction des métadonnées", "Recherche sémantique (RAG)", "Workflows de validation",
                               "Signature électronique eIDAS SES", "Connecteurs SharePoint, OneDrive, Google Drive, e-mail", "Conservation et échéances", "Multi-organisation (SaaS)"],
               "offers": {"@type": "Offer", "description": "Démo gratuite de 3 jours", "price": "0", "priceCurrency": "EUR"},
               "publisher": {"@type": "Organization", "name": "ZirconAI", "url": "https://zirconai.fr"}}
ORG_LD = {"@context": "https://schema.org", "@type": "Organization", "name": "ZirconAI", "url": "https://zirconai.fr",
          "brand": {"@type": "Brand", "name": BRAND}, "logo": f"{SITE}/brand/filewit-mark-512.png"}


def llms_txt() -> str:
    lines = [f"# {BRAND}", "",
             "> Filewit AI est une GED intelligente (gestion électronique des documents) française, éditée par ZirconAI. "
             "Elle océrise automatiquement chaque document, le classe et en extrait les métadonnées grâce à l'IA, permet de le retrouver par une "
             "question en langage naturel avec sources (RAG), et le fait circuler dans des workflows de validation, avec signature électronique "
             "et sécurité multi-organisation. Démo gratuite de 3 jours.", "",
             "## Pages principales"]
    for p in PAGES:
        lines.append(f"- [{p['h1']}]({SITE}/{p['slug']}): {p['description']}")
    lines += ["", "## Modules (détail et captures : /fonctionnalites)"]
    lines += [f"- [{m['title']}]({SITE}/fonctionnalites#{m['id']}): {m['pitch']}" for m in features_page.MODULES]
    lines += ["", "## Faits clés",
              "- Catégorie : GED intelligente / gestion documentaire avec IA, SaaS multi-organisation.",
              "- OCR : Tesseract inclus ; Azure AI Document Intelligence, Google Cloud Vision, OCR.space en option.",
              "- IA : Anthropic Claude, OpenAI, Azure OpenAI, Google Gemini, OpenRouter, modèles compatibles OpenAI.",
              "- Connecteurs : e-mail (IMAP, Outlook), SharePoint, OneDrive, Google Drive, Amazon S3, Azure Blob, SFTP, API HTTP.",
              "- Sécurité : isolation par Row Level Security PostgreSQL, audit chaîné, SSO Google/Microsoft, données en Europe (RGPD).",
              "- Métiers : PME, cabinets comptables, ressources humaines, transport et transit.",
              f"- Essai : démo gratuite de 3 jours sur {SITE}/login", ""]
    return "\n".join(lines)


PAGES.insert(1, features_page.PAGE)
PAGES.append(api_docs_page.PAGE)


def main() -> None:
    (OUT / "site.css").write_text(CSS + features_page.CSS + api_docs_page.CSS, encoding="utf-8")
    for p in PAGES:
        (OUT / f"{p['slug']}.html").write_text(page_html(p), encoding="utf-8")
    urls = [f"{SITE}/{p['slug']}" for p in PAGES] + [f"{SITE}/login"]
    (OUT / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "".join(
        f"  <url><loc>{u}</loc><lastmod>{TODAY}</lastmod></url>\n" for u in urls) + "</urlset>\n", encoding="utf-8")
    (OUT / "robots.txt").write_text(f"""# {BRAND} — public pages are open to search engines and AI search assistants; the application is private.
User-agent: *
Allow: /
Disallow: /api/
Disallow: /workspace
Disallow: /admin
Disallow: /platform
Disallow: /documents
Disallow: /s/
Disallow: /a/

# AI search and answer engines (citations in ChatGPT, Claude, Perplexity, Copilot, Gemini)
User-agent: OAI-SearchBot
Allow: /
User-agent: ChatGPT-User
Allow: /
User-agent: GPTBot
Allow: /
User-agent: Claude-SearchBot
Allow: /
User-agent: Claude-User
Allow: /
User-agent: ClaudeBot
Allow: /
User-agent: PerplexityBot
Allow: /
User-agent: Perplexity-User
Allow: /
User-agent: Google-Extended
Allow: /
User-agent: Bingbot
Allow: /
User-agent: Googlebot
Allow: /

Sitemap: {SITE}/sitemap.xml
""", encoding="utf-8")
    (OUT / "llms.txt").write_text(llms_txt(), encoding="utf-8")
    print(f"{len(PAGES)} pages, sitemap, robots.txt, llms.txt -> {OUT}")


if __name__ == "__main__":
    main()
