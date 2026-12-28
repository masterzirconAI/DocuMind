"""Content of the public "Fonctionnalités" page: every module with a short presentation, details and a real
screenshot of the application (demo data), plus a savings calculator whose assumptions the visitor sets.

Screenshots live in frontend/public/ecrans/*.webp (1280x800), taken from the running application with demo data.
No figure on this page is a measured customer result: the calculator only multiplies the visitor's own inputs."""

from __future__ import annotations

from html import escape

# (family id, family title, family intro) — mirrors the application's own "Traitement | Configuration" modes
FAMILIES = [
    ("traitement", "Le travail quotidien",
     "Ce que voient les personnes qui reçoivent, valident et retrouvent les documents, tous les jours."),
    ("intelligence", "Les assistants IA",
     "Des assistants qui lisent vos documents, répondent avec leurs sources et préparent le travail, sans jamais décider à votre place."),
    ("configuration", "Le paramétrage",
     "Ce que l'administrateur règle une fois pour toute l'organisation : types, règles, connexions, droits, conformité."),
]

# id, family, title, one-line pitch, presentation, details, screenshot(s), alt text
MODULES: list[dict] = [
    {"id": "accueil", "family": "traitement", "title": "Accueil « En attente de moi »",
     "pitch": "Chaque matin, la liste de ce qui attend une action de votre part.",
     "intro": "L'accueil rassemble ce qui vous concerne directement : documents à approuver, interventions attendues dans un circuit, avis demandés par un collègue, vos documents refusés ou mis en attente avec leur motif. Les indicateurs du haut sont calculés sur vos vraies données.",
     "details": ["Raccourcis : déposer, demander à Lina, valider, projets", "Compteurs réels : documents, à valider, stockage utilisé, utilisateurs",
                 "Onglets : à approuver, intervention attendue, avis demandés, refusés ou en attente", "Rapports épinglés par l'utilisateur"],
     "shots": ["home"], "alt": "Accueil de Doctasens AI avec les documents en attente de validation"},
    {"id": "poste", "family": "traitement", "title": "Poste de traitement",
     "pitch": "Un écran en trois volets pour traiter les documents à la chaîne.",
     "intro": "Inspiré des grandes GED d'entreprise, le poste de traitement montre à gauche les corbeilles et les files de workflow avec leurs compteurs, au centre la liste filtrable avec l'état de chaque document, à droite sa fiche : propriétés, métadonnées, transitions possibles, droits d'accès et historique.",
     "details": ["Corbeilles : mes tâches, à valider, à traiter, mes documents, extraits par moi", "Une file par état de workflow, avec le nombre qui vous est assigné",
                 "Transitions directement depuis la fiche, files mises à jour aussitôt", "Onglet « Droits » : qui voit ce document et pourquoi"],
     "shots": ["workspace"], "alt": "Poste de traitement en trois volets avec files de workflow et fiche du document"},
    {"id": "documents", "family": "traitement", "title": "Documents et visionneuse",
     "pitch": "Tous les documents, leurs versions et leur aperçu, au même endroit.",
     "intro": "La liste des documents se filtre par dossier, type, statut, tag, date ou valeur de métadonnée, et s'enregistre en vues personnelles ou partagées. La visionneuse affiche PDF, Word, Excel, PowerPoint et TIFF sans téléchargement, avec les métadonnées, les objets liés, les circuits, les notes et la discussion à côté.",
     "details": ["Affichage en détails, liste façon SharePoint, icônes façon Windows ou cartes avec aperçu", "Aperçu côte à côte de 2 à 4 documents",
                 "Glisser-déposer de fichiers directement dans la liste", "Envoi par e-mail en pièce jointe ou par lien sécurisé"],
     "shots": ["documents", "viewer"], "alt": "Liste des documents et visionneuse avec métadonnées"},
    {"id": "ocr", "family": "traitement", "title": "Dépôt intelligent et OCR automatique",
     "pitch": "Chaque document reçu est lu, vérifié et préparé sans intervention.",
     "intro": "À chaque dépôt, le centre de traitement enchaîne les étapes et les affiche en direct : contrôle antivirus, détection des doublons (empreinte du fichier puis du contenu), OCR des scans, découpage des lots, classement, extraction des métadonnées, indexation. Une étape en échec est relancée automatiquement puis signalée.",
     "details": ["OCR Tesseract inclus ; OCR.space, Azure ou Google Vision au choix du Pilote", "Avertissement « ce document existe déjà » avant l'envoi",
                 "Découpage d'un lot PDF en documents séparés, avec revue page par page", "Traitement automatique à la réception ou à la demande"],
     "shots": ["processing"], "alt": "Centre de traitement avec les étapes OCR, classement et extraction"},
    {"id": "validation", "family": "traitement", "title": "Classement et extraction par l'IA",
     "pitch": "L'IA propose le type et les informations clés ; une personne valide.",
     "intro": "L'IA reconnaît le type de document (facture, contrat, bulletin…) et en extrait les champs définis par l'administrateur, avec un niveau de confiance et le passage source. Sous le seuil choisi, rien n'est appliqué sans validation : le centre de validation liste les documents à vérifier.",
     "details": ["Confiance et texte source affichés pour chaque valeur", "Seuil de classement automatique réglable par organisation",
                 "Valeurs autorisées respectées, jamais d'écrasement silencieux", "Découverte de nouvelles métadonnées à ajouter au type"],
     "shots": ["validation"], "alt": "Centre de validation des documents classés par l'IA"},
    {"id": "workflows", "family": "traitement", "title": "Workflows et circuits de validation",
     "pitch": "Des circuits d'approbation ou des workflows à états, dessinés sans code.",
     "intro": "Deux façons de faire circuler les documents : des circuits multi-étapes (une personne, un rôle, « un seul » ou « tous »), déclenchés à la main ou automatiquement selon les métadonnées ; ou des workflows à états dessinés graphiquement, avec qui a le droit de passer chaque transition. Un workflow peut aussi être décrit à l'IA.",
     "details": ["Délais, rappels et escalade automatiques", "Motif obligatoire pour tout refus ou mise en attente",
                 "Modèle d'e-mail par étape, commentaire obligatoire au choix", "Assignation à une personne ou à un assistant IA pour avis"],
     "shots": ["admin-workflows"], "alt": "Liste des workflows de validation"},
    {"id": "signature", "family": "traitement", "title": "Signature électronique",
     "pitch": "Faire signer un document par des collègues ou des externes, en ligne.",
     "intro": "Signature électronique simple (eIDAS SES) : signataires internes ou externes, en parallèle ou dans l'ordre, lien personnel à usage unique, signature dessinée sur ordinateur ou mobile. Le document signé reçoit une page de certificat avec les preuves (horodatage, IP, empreinte SHA-256).",
     "details": ["Relances automatiques et refus motivé", "Page de signature publique adaptée au mobile",
                 "Version signée ajoutée au document d'origine", "Certification de l'organisation par cachet Azure Key Vault (optionnelle)"],
     "shots": ["signatures"], "alt": "Suivi des demandes de signature"},
    {"id": "versions", "family": "traitement", "title": "Versions, check-out et traçabilité",
     "pitch": "Chaque modification garde sa version, chaque document son identifiant unique.",
     "intro": "Un document se modifie sans risque d'écrasement : on l'extrait (check-out), il est verrouillé pour les autres, puis on le réintègre (check-in) avec le fichier modifié, qui devient une nouvelle version. L'historique montre qui a déposé chaque version, quand, avec quel commentaire, et permet d'en télécharger ou d'en restaurer une. Chaque document porte un GUID unique, écrit aussi sur le fichier stocké, quel que soit le stockage.",
     "details": ["Filtres intégrés : extraits, extraits depuis plus de 48 h, extraits par moi", "Alerte au créateur et aux participants au-delà de 48 h d'extraction (délai réglable)",
                 "Extraction et réintégration aussi par l'API REST", "Corbeille : document supprimé restaurable pendant deux mois"],
     "shots": ["versions"], "alt": "Historique des versions d'un document avec auteur, date, empreinte et restauration"},
    {"id": "collaboration", "family": "traitement", "title": "Partage externe et collaboration",
     "pitch": "Faire lire, commenter ou valider un document par quelqu'un qui n'a pas de compte.",
     "intro": "Un utilisateur partage un ou plusieurs documents avec une personne extérieure par un lien sécurisé, ou lui affecte un document pour qu'elle commente ou valide une étape du workflow. En interne, on lance une discussion sur un document ou un classeur avec les collègues concernés, et l'on pose des notes rouges, jaunes ou blanches sur les pages sans toucher au fichier.",
     "details": ["Partage externe activé par le Pilote, l'administrateur et la licence de l'utilisateur", "Lien avec expiration, mot de passe, lecture seule, journal d'accès, révocation",
                 "Discussions avec mentions, clôturées par leur initiateur, historique conservé", "Signature DocuSign en plus de la signature intégrée"],
     "shots": ["shares"], "alt": "Partages externes avec liens actifs, accès enregistrés et révocation"},
    {"id": "lina", "family": "intelligence", "title": "Lina, l'assistante documentaire",
     "pitch": "Posez une question en français, obtenez la réponse avec ses sources.",
     "intro": "Lina répond uniquement à partir de vos documents, en citant les passages utilisés (document et page). Elle combine recherche par mots-clés et recherche par le sens. Sans passage pertinent, elle répond qu'elle n'a rien trouvé plutôt que d'inventer. Elle ne voit que les documents que vous avez le droit de voir.",
     "details": ["Citations cliquables vers le document et la page", "Périmètre : un document, un dossier ou tous vos documents",
                 "Réponse affichée au fil de l'eau, historique des conversations", "Résumé d'un document en un clic"],
     "shots": ["lina"], "alt": "Lina répond à une question avec deux sources citées"},
    {"id": "victor", "family": "intelligence", "title": "Victor, l'orchestrateur",
     "pitch": "Demandez une recherche, un comptage, un rapport : Victor s'en charge.",
     "intro": "Victor est disponible sur chaque écran. Il compte, cherche, crée des filtres et des rapports, lit un document, interroge Lina ou un agent spécialisé, toujours avec vos droits. Les actions qui modifient quelque chose (traiter, taguer, lancer un workflow) sont proposées puis confirmées par vous.",
     "details": ["Contexte transmis : sélection, document ouvert, module en cours", "Délégations : à la réception d'un document, d'une tâche, chaque jour",
                 "Historique des traitements effectués", "Aucune action sans confirmation, sauf délégation automatique choisie"],
     "shots": ["victor"], "alt": "Conversation avec Victor"},
    {"id": "rediger", "family": "intelligence", "title": "Rédiger avec Victor",
     "pitch": "Un courrier ou un document rédigé, mis en page et classé.",
     "intro": "Donnez vos consignes, le type de document, la langue et éventuellement un document de référence : Victor rédige le titre, le corps et les métadonnées sans inventer (les éléments inconnus sont marqués « à compléter »). Vous corrigez, vous voyez l'aperçu avec le modèle de l'organisation, et le PDF est créé et classé.",
     "details": ["Modèle de mise en page par type, d'après votre logo ou votre papier à en-tête", "Métadonnées du type remplies et validables",
                 "Tag « rédigé-par-victor » pour la traçabilité", "Document indexé et retrouvable par Lina"],
     "shots": ["write"], "alt": "Formulaire de rédaction avec Victor"},
    {"id": "agents", "family": "intelligence", "title": "Agents IA spécialisés",
     "pitch": "Neuf experts prêts à l'emploi, et les vôtres en plus.",
     "intro": "Chef de projet, PMO, Scrum Master, architecte, business analyst, QA, expert documentaire… Chaque agent a sa mission, ses outils et ses sources, et travaille avec vos droits. Quand il veut créer une tâche ou un risque, il vous présente l'action à confirmer. L'administrateur peut créer ses propres agents.",
     "details": ["Prompt, modèle, outils et rôles autorisés réglables", "Quotas mensuels et quotidiens par utilisateur",
                 "Actions en attente : Confirmer / Refuser", "Les agents peuvent se consulter entre eux (module IA agentique)"],
     "shots": ["agents"], "alt": "Le chef de projet IA propose un plan d'action et un risque à confirmer"},
    {"id": "projets", "family": "intelligence", "title": "Gestion de projet",
     "pitch": "Scrum, Kanban ou cycle en V, avec une analyse de santé automatique.",
     "intro": "Projets, épopées, tâches, anomalies, sprints, jalons, dépendances et risques, avec tableau Kanban, backlog, planning Gantt et capacité de l'équipe sur plusieurs projets. La vue d'ensemble calcule l'avancement, la vélocité, le burndown et une date de fin prévue à partir des données réelles.",
     "details": ["Dépendances : une tâche ne passe pas « terminé » si une dépendance est ouverte", "Matrice des risques probabilité × impact",
                 "Charge et surcharges par personne, multi-projets", "Daily, revue et rétrospective de sprint"],
     "shots": ["project-overview", "project-board"], "alt": "Vue d'ensemble d'un projet et tableau Kanban"},
    {"id": "reporting", "family": "intelligence", "title": "Reporting",
     "pitch": "Des tableaux et graphiques sur vos documents et vos circuits.",
     "intro": "Rapports personnels ou d'organisation sur deux dimensions (type, statut, mois, valeur de métadonnée…), avec somme ou moyenne d'un montant, rapports de workflow et export CSV. Chaque lecteur voit le résultat calculé avec ses propres droits. Un rapport partagé est validé par l'administrateur.",
     "details": ["Aperçu en direct pendant la conception", "Épinglage sur l'accueil",
                 "Victor peut créer un rapport à votre demande", "Export CSV"],
     "shots": ["reports"], "alt": "Rapport des documents par type"},
    {"id": "risques", "family": "intelligence", "title": "Gestion des risques par métier",
     "pitch": "Les risques détectés dans vos documents, chiffrés et suivis.",
     "intro": "À partir de cinq modèles métier (PME, cabinet comptable, RH, transport…), la plateforme détecte chaque jour des situations à risque sur vos vraies données : factures échues, doublons de factures, contrats à échéance, fins de CDD, titres de séjour, documents de flotte… Chaque risque a un score, une exposition en euros et un plan de traitement.",
     "details": ["Carte des risques 5 × 5 et évolution sur 90 jours", "25 scénarios fournis, seuils réglables",
                 "Un risque se ferme seul quand plus rien n'est détecté", "Module activé par l'administrateur, éteint par défaut"],
     "shots": ["risks"], "alt": "Tableau de bord des risques avec carte 5 par 5"},
    {"id": "smart-builder", "family": "configuration", "title": "Smart Builder : structure et workflows",
     "pitch": "Construire la GED à partir d'un Excel, d'un BPMN ou d'une simple phrase, puis vérifier avant de publier.",
     "intro": "L'administrateur (ou le Pilote pour une organisation cliente) importe un fichier Excel que l'IA comprend, dessine à la main, modifie la structure existante ou la décrit par des prompts : types de documents, champs, référentiels, dossiers. Les workflows se construisent de la même façon, y compris depuis un BPMN ou une procédure Word. Tout reste en brouillon jusqu'à la vérification : changements prévus, erreurs bloquantes et recommandations de sécurité de l'IA.",
     "details": ["Import Excel / CSV, BPMN (Bizagi, Camunda, draw.io), procédure Word ou PDF", "Mode « s'ajoute » ou « remplace », retour à la structure précédente",
                 "Recommandations de sécurité : champs sensibles, transitions ouvertes, séparation des rôles", "Affectation automatique par équilibrage de charge dans les workflows"],
     "shots": ["builder"], "alt": "Smart Builder : brouillon de structure documentaire, import Excel et prompts"},
    {"id": "types", "family": "configuration", "title": "Types documentaires et métadonnées",
     "pitch": "Décrire vos documents une fois, pour que tout le reste s'automatise.",
     "intro": "Pour chaque type (facture, contrat, bulletin…), l'administrateur définit les champs à extraire, les valeurs autorisées, la règle de nommage, le classeur, l'OCR, la validation humaine et la conservation. Les schémas sont versionnés. Des socles métier prêts à installer créent types, rôles et groupes d'un coup.",
     "details": ["Champs texte, nombre, montant, date, liste, référence vers un référentiel", "Nommage automatique et unicité par empreinte",
                 "Référentiels (fournisseurs, clients, projets) liés aux documents", "Socles : GED générique, PME, cabinet comptable, RH, transport"],
     "shots": ["admin-document-types"], "alt": "Concepteur de types documentaires"},
    {"id": "regles", "family": "configuration", "title": "Événements, règles et scripts",
     "pitch": "« Quand une facture de plus de 10 000 € arrive, prévenir le DAF. »",
     "intro": "Les gestionnaires d'événements réagissent à la création, la modification, l'ouverture ou la suppression d'un document ou d'une fiche, avec des conditions et des actions : notifier, renseigner un champ, taguer, lancer un workflow, appliquer une consigne IA ou un script restreint exécuté dans un bac à sable. Une règle peut être décrite à l'IA en français.",
     "details": ["Script restreint : pas d'import, pas de boucle infinie, 5 000 pas au plus", "Test d'un script sur un document sans rien modifier",
                 "Relance automatique des documents refusés ou en attente", "Le code C# collé est converti dans le langage restreint, jamais exécuté tel quel"],
     "shots": ["admin-automation"], "alt": "Écran des événements et règles"},
    {"id": "politiques", "family": "configuration", "title": "Modèles, échéances et protection",
     "pitch": "Mise en page, rappels d'échéance et copies protégées, par type.",
     "intro": "Par type de document : un modèle de mise en page proposé d'après le logo, des échéances (date lue dans une métadonnée ou N jours après l'arrivée) avec rappels et tag « en retard », et une protection des copies remises : texte rendu difficile à océriser et empreinte invisible qui permet de retrouver l'origine d'une fuite.",
     "details": ["Liste des échéances des 30 prochains jours", "Papier à en-tête importé (PDF ou image)",
                 "« Retrouver l'origine d'une copie » à partir d'un fichier trouvé", "Limite affichée : aucune protection n'empêche totalement la lecture d'un document"],
     "shots": ["admin-document-policies"], "alt": "Modèles, échéances et protection par type"},
    {"id": "integrations", "family": "configuration", "title": "Intégrations et connecteurs",
     "pitch": "Les documents arrivent seuls depuis vos e-mails et vos espaces de stockage.",
     "intro": "Connecteurs d'import : boîte e-mail (IMAP ou Microsoft 365), SharePoint, OneDrive, Google Drive, Amazon S3, Azure Blob, SFTP, dossier surveillé, API HTTPS. Un e-mail reçu est classé avec ses pièces jointes et ses liens vidéo ; les vidéos sont transcrites et résumées. Pour vos logiciels : une API REST qui importe documents et référentiels en un appel, et des webhooks signés.",
     "details": ["API REST documentée publiquement (page /api-rest), façon M-Files", "Listes SharePoint et tableurs importés comme référentiels",
                 "Chaque source activée par le Pilote, paramétrée par l'administrateur", "Webhooks signés HMAC avec relances"],
     "shots": ["admin-integrations"], "alt": "Écran des intégrations et connecteurs"},
    {"id": "utilisateurs", "family": "configuration", "title": "Utilisateurs, rôles et connexion",
     "pitch": "Qui voit quoi, qui fait quoi, et comment chacun se connecte.",
     "intro": "Invitation par lien, import Excel de centaines d'utilisateurs avec analyse avant exécution, rôles et permissions, groupes de sécurité, matrice d'accès par type de document, services cloisonnés. Connexion Google ou Microsoft propre à l'organisation, domaines vérifiés, verrouillage après échecs répétés.",
     "details": ["Rôles personnalisés sans élévation de privilèges", "Sessions ouvertes visibles, fermeture à distance",
                 "Licences de modules attribuées par utilisateur", "Garde du dernier administrateur"],
     "shots": ["admin-users"], "alt": "Gestion des utilisateurs et des rôles"},
    {"id": "ia-config", "family": "configuration", "title": "Intelligence IA",
     "pitch": "Choisir son fournisseur d'IA, ses prompts et suivre la consommation.",
     "intro": "Chaque organisation peut utiliser l'IA de la plateforme ou brancher son propre fournisseur (OpenAI, Anthropic, Azure OpenAI, Gemini, Mistral, Ollama…). Les prompts sont versionnés et testés avant publication. La consommation est enregistrée appel par appel, avec quotas de crédits.",
     "details": ["Clés chiffrées, jamais réaffichées", "Secours automatique vers un autre fournisseur",
                 "Prompt Studio : version, test, retour arrière", "Moteur RAG configurable (embeddings, recherche, citations)"],
     "shots": ["admin-ai"], "alt": "Réglages des fournisseurs d'IA"},
    {"id": "audit", "family": "configuration", "title": "Audit, conservation et conformité",
     "pitch": "Chaque action tracée dans un journal infalsifiable.",
     "intro": "Le journal d'audit est chaîné cryptographiquement : toute modification ou suppression d'une entrée serait détectée par la vérification d'intégrité. La conservation par type propose archivage ou destruction à l'échéance, jamais sans décision ; le blocage juridique fige un document. Données hébergées en Europe.",
     "details": ["Vérification d'intégrité du journal en un clic, export CSV", "Isolation des organisations par la base de données (RLS)",
                 "Historique métier et historique technique de chaque document", "Purge de la corbeille selon la durée choisie"],
     "shots": ["admin-audit"], "alt": "Journal d'audit avec vérification d'intégrité"},
]

ALSO = [
    ("Partage externe sécurisé", "lien avec expiration, mot de passe, lecture seule, journal d'accès, révocation"),
    ("Classeurs", "documents regroupés automatiquement par client, fournisseur ou dossier"),
    ("Demandes d'information", "demander un avis ou un complément à un collègue, avec échéance"),
    ("Annonces", "messages en pop-up jusqu'à confirmation, avec réponses suivies"),
    ("Traduction", "à la réception, à la demande ou comme étape de workflow, original conservé"),
    ("Multiservices", "services cloisonnés dans une même organisation, référentiels partagés au choix"),
    ("Stockage au choix", "plateforme, Cloudflare R2, Amazon S3, Azure Blob ou Azure Files"),
    ("Assignations", "envoyer un document pour revue à une personne ou à un assistant IA"),
    ("Notes et discussions", "notes privées ou partagées, mentions, historique des modifications"),
    ("Version mobile et anglais", "écrans principaux adaptés au téléphone, interface FR / EN"),
    ("Démo gratuite de 3 jours", "organisation créée en une minute, sans carte bancaire"),
    ("Support intégré", "signaler un problème avec un résumé des erreurs récentes"),
]

STEPS = [
    ("Le document arrive", "e-mail, scanner, SharePoint, dépôt"),
    ("Il est lu", "antivirus, doublons, OCR"),
    ("Il est compris", "type, informations clés, confiance"),
    ("Il est validé et circule", "validation, workflow, signature"),
    ("Il est retrouvé", "recherche, Lina, Victor, rapports"),
]


def _shot(name: str, alt: str, idx: int) -> str:
    a = escape(alt) + (f" ({idx + 1})" if idx else "")
    return (f'<button type="button" class="shot" data-full="/ecrans/{name}.webp" aria-label="Agrandir : {a}">'
            f'<span class="bar" aria-hidden="true"><i></i><i></i><i></i></span>'
            f'<img src="/ecrans/{name}.webp" alt="{a}" width="1280" height="800" loading="lazy" decoding="async"></button>')


def _module(m: dict, n: int) -> str:
    shots = "".join(_shot(s, m["alt"], i) for i, s in enumerate(m["shots"]))
    details = "".join(f"<li>{escape(d)}</li>" for d in m["details"])
    return (f'<article class="mod" id="{m["id"]}" aria-labelledby="t-{m["id"]}"><div class="mod-text"><p class="mod-n">{n:02d}</p>'
            f'<h3 id="t-{m["id"]}"><a class="anchor" href="#{m["id"]}">{escape(m["title"])}</a></h3>'
            f'<p class="pitch">{escape(m["pitch"])}</p><p>{escape(m["intro"])}</p><h4 class="sr">Points clés — {escape(m["title"])}</h4><ul>{details}</ul></div>'
            f'<div class="mod-shots{" two" if len(m["shots"]) > 1 else ""}">{shots}</div></article>')


SITE_URL = "https://doctasensai.zirconai.fr"


def structured_data() -> list[dict]:
    """schema.org for this page: the list of modules (each with its anchor) and the application's feature list,
    so search engines and AI assistants can read the modules without running any script."""
    url = f"{SITE_URL}/fonctionnalites"
    fam = {fid: t for fid, t, _ in FAMILIES}
    return [
        {"@context": "https://schema.org", "@type": "ItemList", "name": "Modules de Doctasens AI", "url": url,
         "numberOfItems": len(MODULES), "itemListOrder": "https://schema.org/ItemListOrderAscending",
         "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": f"{url}#{m['id']}", "name": m["title"],
                              "description": f"{m['pitch']} {m['intro']}",
                              "image": f"{SITE_URL}/ecrans/{m['shots'][0]}.webp"} for i, m in enumerate(MODULES)]},
        {"@context": "https://schema.org", "@type": "SoftwareApplication", "name": "Doctasens AI", "url": url,
         "applicationCategory": "BusinessApplication", "applicationSubCategory": "GED intelligente (gestion électronique des documents)",
         "operatingSystem": "Web", "inLanguage": "fr-FR",
         "featureList": [f"{m['title']} ({fam[m['family']]}) : {m['pitch']}" for m in MODULES],
         "screenshot": [f"{SITE_URL}/ecrans/{m['shots'][0]}.webp" for m in MODULES],
         "offers": {"@type": "Offer", "price": "0", "priceCurrency": "EUR", "description": "Démo gratuite de 3 jours"}},
    ]


def body() -> str:
    plan = "".join(
        f'<div class="plan-col"><h3>{escape(t)}</h3><p>{escape(intro)}</p><ol>' + "".join(
            f'<li><a href="#{m["id"]}">{escape(m["title"])}</a><span class="plan-pitch">{escape(m["pitch"])}</span></li>' for m in MODULES if m["family"] == fid) + "</ol></div>"
        for fid, t, intro in FAMILIES)
    flow = "".join(f'<li><strong>{escape(a)}</strong><span>{escape(b)}</span></li>' for a, b in STEPS)
    n = 0
    fams = []
    for fid, title, intro in FAMILIES:
        mods = []
        for m in MODULES:
            if m["family"] == fid:
                n += 1
                mods.append(_module(m, n))
        fams.append(f'<section class="fam" id="famille-{fid}" aria-labelledby="h-{fid}"><h2 id="h-{fid}">{escape(title)}</h2>'
                    f'<p class="fam-intro">{escape(intro)}</p>{"".join(mods)}</section>')
    also = "".join(f"<li><strong>{escape(a)}</strong> — {escape(b)}</li>" for a, b in ALSO)
    return f"""<section aria-labelledby="h-parcours"><h2 id="h-parcours">Le parcours d'un document</h2>
<ol class="flow">{flow}</ol></section>
<section aria-labelledby="h-plan"><h2 id="h-plan">Plan de la plateforme</h2>
<p>L'application a deux modes, comme sur cette page : <strong>Traitement</strong> pour le travail quotidien, <strong>Configuration</strong> pour l'administrateur. Les assistants IA sont présents dans les deux. Les captures ci-dessous sont celles de l'application réelle, avec des données de démonstration ; cliquez pour agrandir.</p>
<div class="plan">{plan}</div></section>
{''.join(fams)}
<section aria-labelledby="h-aussi"><h2 id="h-aussi">Et aussi</h2><ul class="also">{also}</ul></section>
{CALC}
<dialog id="zoom" aria-label="Capture agrandie"><form method="dialog"><button class="close" aria-label="Fermer">Fermer</button></form><img alt=""></dialog>
<script>
(function(){{var d=document.getElementById('zoom'),im=d.querySelector('img');
document.querySelectorAll('.shot').forEach(function(b){{b.addEventListener('click',function(){{im.src=b.dataset.full;im.alt=b.querySelector('img').alt;d.showModal()}})}});
d.addEventListener('click',function(e){{if(e.target===d)d.close()}});}})();
</script>"""


CALC = """<section class="calc" id="calcul" aria-labelledby="h-calc"><h2 id="h-calc">Calculer votre bénéfice</h2>
<p>Renseignez vos propres chiffres. Les valeurs proposées ne sont que des points de départ : le calcul se contente de multiplier vos hypothèses, il ne s'appuie sur aucune promesse de résultat.</p>
<form id="roi" class="calc-grid" onsubmit="return false">
<fieldset><legend>Votre activité</legend>
<label>Personnes qui manipulent des documents<input type="number" name="people" min="1" step="1" value="5"></label>
<label>Documents reçus par mois<input type="number" name="docs" min="0" step="10" value="800"></label>
<label>Coût horaire chargé d'une personne (€)<input type="number" name="rate" min="0" step="1" value="35"></label>
<label>Jours travaillés par mois<input type="number" name="days" min="1" max="31" step="1" value="21"></label>
</fieldset>
<fieldset><legend>Aujourd'hui</legend>
<label>Minutes de saisie et de classement par document<input type="number" name="minDoc" min="0" step="0.5" value="4"></label>
<label>Minutes passées à chercher des documents, par personne et par jour<input type="number" name="minSearch" min="0" step="1" value="20"></label>
<label>Pages imprimées ou archivées sur papier par mois<input type="number" name="pages" min="0" step="50" value="1500"></label>
<label>Coût d'une page (impression, papier, archivage, en €)<input type="number" name="pageCost" min="0" step="0.01" value="0.05"></label>
</fieldset>
<fieldset><legend>Avec Doctasens AI (vos hypothèses)</legend>
<label>Part du temps de saisie et de classement évitée (%)<input type="number" name="gainDoc" min="0" max="100" step="5" value="60"></label>
<label>Part du temps de recherche évitée (%)<input type="number" name="gainSearch" min="0" max="100" step="5" value="50"></label>
<label>Part du papier évitée (%)<input type="number" name="gainPaper" min="0" max="100" step="5" value="50"></label>
<label>Coût mensuel de votre abonnement (€, selon votre devis)<input type="number" name="sub" min="0" step="10" value="0"></label>
</fieldset>
</form>
<div class="result" aria-live="polite">
<div class="big"><span id="r-year">—</span><small>gagnés par an</small></div>
<dl>
<div><dt>Heures libérées par mois</dt><dd id="r-hours">—</dd></div>
<div><dt>Soit en équivalent temps plein</dt><dd id="r-fte">—</dd></div>
<div><dt>Gain mensuel brut</dt><dd id="r-month">—</dd></div>
<div><dt>Gain mensuel net de l'abonnement</dt><dd id="r-net">—</dd></div>
<div><dt>Retour sur investissement</dt><dd id="r-roi">—</dd></div>
</dl>
<details class="formula"><summary>Voir le calcul</summary>
<p>Saisie : documents × minutes par document × part évitée ÷ 60.<br>Recherche : personnes × minutes par jour × jours × part évitée ÷ 60.<br>Gain en temps : heures libérées × coût horaire. Papier : pages × coût par page × part évitée.<br>Équivalent temps plein : heures libérées ÷ 151,67 h. Retour sur investissement : gain net ÷ abonnement.</p></details>
<a class="cta" href="/login">Vérifier sur vos documents : démo gratuite de 3 jours</a>
</div>
<script>
(function(){var f=document.getElementById('roi');
var eur=new Intl.NumberFormat('fr-FR',{style:'currency',currency:'EUR',maximumFractionDigits:0}),num=new Intl.NumberFormat('fr-FR',{maximumFractionDigits:1});
function v(n){var x=parseFloat(f.elements[n].value);return isFinite(x)&&x>0?x:0}
function $(i){return document.getElementById(i)}
function run(){var hDoc=v('docs')*v('minDoc')*Math.min(v('gainDoc'),100)/100/60;
var hSearch=v('people')*v('minSearch')*v('days')*Math.min(v('gainSearch'),100)/100/60;
var h=hDoc+hSearch,paper=v('pages')*v('pageCost')*Math.min(v('gainPaper'),100)/100,gross=h*v('rate')+paper,sub=v('sub'),net=gross-sub;
$('r-hours').textContent=num.format(h)+' h';$('r-fte').textContent=num.format(h/151.67)+' ETP';
$('r-month').textContent=eur.format(gross);
$('r-net').textContent=sub?eur.format(net):'renseignez votre abonnement';
$('r-roi').textContent=sub?(net>=0?num.format(net/sub)+' € gagnés pour 1 € payé':'abonnement supérieur au gain estimé'):'—';
$('r-year').textContent=eur.format((sub?net:gross)*12);}
f.addEventListener('input',run);run();})();
</script></section>"""

CSS = """
.flow{list-style:none;padding:0;display:grid;grid-template-columns:repeat(5,1fr);gap:0;counter-reset:s;margin:18px 0 0}
.flow li{position:relative;padding:16px 18px 16px 0;border-top:3px solid var(--a1);margin:0;max-width:none}
.flow li:not(:last-child)::after{content:"";position:absolute;top:-8px;right:10px;width:13px;height:13px;border-top:3px solid var(--a1);border-right:3px solid var(--a1);transform:rotate(45deg)}
.flow strong{display:block;font-size:1.02rem}.flow span{color:var(--muted);font-size:.92rem}
.plan{display:grid;grid-template-columns:repeat(3,1fr);gap:0;border:1px solid var(--line);border-radius:12px;background:var(--card);margin-top:18px}
.plan-col{padding:20px 22px}.plan-col+.plan-col{border-left:1px solid var(--line)}
.plan-pitch{display:block;font-size:.82rem;color:var(--muted);margin:1px 0 6px}
.mod h3 a.anchor{color:inherit;text-decoration:none}.mod h3 a.anchor:hover{text-decoration:underline}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.plan-col h3{margin:0 0 6px;font-size:1.08rem}.plan-col p{font-size:.9rem;color:var(--muted);margin:0 0 10px}
.plan-col ol{margin:0;padding-left:1.4em}.plan-col li{margin:4px 0}.plan-col a{text-decoration:none}.plan-col a:hover{text-decoration:underline}
.fam{margin-top:64px}.fam>h2{font-size:1.8rem;border-bottom:1px solid var(--line);padding-bottom:10px}
.fam-intro{color:var(--muted);font-size:1.05rem}
.mod{display:grid;grid-template-columns:minmax(0,5fr) minmax(0,7fr);gap:36px;align-items:start;padding:40px 0;border-bottom:1px solid var(--line);scroll-margin-top:16px}
.mod:nth-of-type(even) .mod-text{order:2}
.mod-n{font-weight:600;color:var(--a2);margin:0;font-variant-numeric:tabular-nums}
.mod h3{font-size:1.4rem;margin:2px 0 6px;line-height:1.25}
.pitch{font-size:1.08rem;font-weight:600;color:var(--ink)!important;margin:0 0 10px}
.mod-text p,.mod-text li{font-size:.97rem}.mod-text ul{margin:12px 0 0}
.mod-shots{display:grid;gap:14px}
.shot{display:block;width:100%;padding:0;border:1px solid #cbd5e1;border-radius:10px;overflow:hidden;background:#fff;cursor:zoom-in;box-shadow:0 12px 32px -14px rgba(15,23,42,.35);text-align:left}
.shot .bar{display:flex;gap:6px;padding:8px 10px;background:#e2e8f0;border-bottom:1px solid #cbd5e1}.shot .bar i{width:9px;height:9px;border-radius:50%;background:#94a3b8}
.shot img{display:block;width:100%;height:auto}
.shot:focus-visible{outline:3px solid var(--a2);outline-offset:3px}
.also{columns:2;column-gap:40px;padding-left:1.1em}.also li{break-inside:avoid;max-width:none}
#zoom{padding:0;border:0;border-radius:10px;max-width:min(96vw,1400px);background:#0b1220}
#zoom::backdrop{background:rgba(2,6,23,.8)}#zoom img{display:block;max-width:100%;max-height:90vh}
#zoom .close{position:absolute;top:10px;right:10px;background:#0b1220;color:#fff;border:1px solid #475569;border-radius:8px;padding:6px 12px;font:inherit;cursor:pointer}
.calc{margin-top:64px;background:#0b1220;color:#e2e8f0;border-radius:16px;padding:32px}
.calc h2{color:#fff;font-size:1.8rem}.calc>p{color:#cbd5e1!important}
.calc-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:18px;margin:22px 0}
.calc fieldset{border:1px solid #334155;border-radius:12px;padding:14px 16px 6px;margin:0}
.calc legend{padding:0 6px;font-weight:600;color:#fff}
.calc label{display:block;font-size:.88rem;color:#cbd5e1;margin:0 0 12px}
.calc input{display:block;width:100%;margin-top:5px;font:inherit;font-size:1rem;padding:8px 10px;border-radius:8px;border:1px solid #475569;background:#0f172a;color:#fff;font-variant-numeric:tabular-nums}
.calc input:focus-visible{outline:2px solid #a78bfa;border-color:#a78bfa}
.result{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.4fr);gap:8px 32px;align-items:center;background:#111a2e;border:1px solid #334155;border-radius:12px;padding:22px 24px}
.big span{display:block;font-size:clamp(2.2rem,5vw,3.4rem);font-weight:600;color:#fff;line-height:1.1;font-variant-numeric:tabular-nums}
.big small{color:#a5b4fc;font-size:1rem}
.result dl{margin:0;display:grid;gap:6px}.result dl div{display:flex;justify-content:space-between;gap:16px;border-bottom:1px solid #1e293b;padding:5px 0}
.result dt{color:#cbd5e1}.result dd{margin:0;font-weight:600;color:#fff;text-align:right;font-variant-numeric:tabular-nums}
.formula{grid-column:1/-1;color:#94a3b8;font-size:.88rem}.formula summary{cursor:pointer;color:#cbd5e1}.formula p{color:#94a3b8!important;max-width:none}
.result .cta{grid-column:1/-1;justify-self:start;margin:6px 0 0}
@media (max-width:900px){.flow{grid-template-columns:1fr 1fr}.plan{grid-template-columns:1fr}.plan-col+.plan-col{border-left:0;border-top:1px solid var(--line)}
.mod{grid-template-columns:1fr;gap:18px}.mod:nth-of-type(even) .mod-text{order:0}.calc-grid{grid-template-columns:1fr}.result{grid-template-columns:1fr}.also{columns:1}}
@media (max-width:560px){.flow{grid-template-columns:1fr}.flow li::after{display:none}.calc{padding:20px}}
"""

PAGE = {
    "slug": "fonctionnalites",
    "title": "Fonctionnalités de Doctasens AI : GED, OCR, IA, workflows — module par module",
    "h1": "Toutes les fonctionnalités, module par module",
    "description": "Chaque module de Doctasens AI expliqué avec captures d'écran : poste de traitement, OCR, classement par IA, versions et check-out, partage externe, Smart Builder, Lina, Victor, workflows, signature, API REST, audit.",
    "lead": f"{len(MODULES)} modules présentés avec leurs captures d'écran réelles, du document reçu jusqu'au document retrouvé, et un calculateur pour estimer ce que la plateforme vous ferait gagner.",
    "sections": [],
    "faq": [
        ("Les captures montrent-elles la vraie application ?", "Oui : ce sont des captures de l'application réelle, prises avec une organisation de démonstration et des documents fictifs."),
        ("Tous les modules sont-ils inclus ?", "Les modules sont activés par organisation selon l'offre choisie ; certains (risques, IA agentique, connecteurs) sont activés à la demande. La démo de 3 jours donne accès à l'essentiel."),
        ("Comment fiabiliser le calcul de bénéfice ?", "Mesurez pendant la démo le temps réellement gagné sur vos propres documents, puis reportez ces chiffres dans le calculateur."),
    ],
    "custom": True,
}
