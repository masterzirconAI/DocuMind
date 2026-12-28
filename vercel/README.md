# Vercel — commandes Filewit AI

Vercel héberge **l'interface web** (dossier `frontend/`, application Vite/React statique).
**L'API, les workers et le planificateur ne vont pas sur Vercel** : traitements longs (OCR, IA, imports), files Celery,
Redis et tâches planifiées demandent un serveur qui tourne en permanence (voir `docs/DEPLOYMENT.md`,
`docker-compose.prod.yml`). Vercel renvoie les appels `/api/*` vers ce serveur grâce à `frontend/vercel.json`.

Avant le premier déploiement, remplacez dans `frontend/vercel.json` l'adresse
`https://api.filewitai.zirconai.fr` par l'adresse publique réelle de votre API (HTTPS).

## Projet en place

- Équipe Vercel : **ZIRCONAI** · projet : **doctasens-ai** (nom technique d'origine, sans effet sur le site) · dépôt : `masterzirconAI/DocuMind` (branche `main`), dossier racine `frontend`
- Adresses : https://filewitai.zirconai.fr (ajouté le 28/12/2026, en attente du DNS), https://doctasensai.zirconai.fr (ancien nom, gardé pendant la transition) et https://doctasens-ai.vercel.app
- Chaque push sur `main` redéploie la production ; les autres branches (dont `dev`) créent des prévisualisations.
- État : l'interface est en ligne ; les appels `/api/*` répondent 502 tant que l'API n'est pas hébergée
  sur le VPS OVH à `api.filewitai.zirconai.fr` (voir `docs/HEBERGEMENT_OVH.md`, variante « site sur Vercel »).

## Domaine filewitai.zirconai.fr

Ajouté au projet le 28/12/2026 (renommage Doctasens AI → Filewit AI). Le DNS de `zirconai.fr` est chez **OVHcloud** (serveurs `ns200.anycast.me`,
`dns200.anycast.me`). Dans l'espace client OVHcloud → *Web Cloud → Noms de domaine → zirconai.fr → Zone DNS →
Ajouter une entrée* :

| Type | Sous-domaine | Cible / valeur |
|---|---|---|
| CNAME | `filewitai` | `75fa0934194ef6b0.vercel-dns-017.com.` |
| TXT | `_vercel` | `vc-domain-verify=filewitai.zirconai.fr,8ad14da735e22ca33ca8` |

Supprimez d'abord tout autre enregistrement existant pour `filewitai` (A, AAAA ou CNAME). Le TXT prouve que le
domaine vous appartient (il est rattaché à un autre compte Vercel) ; il peut être retiré après vérification.
Propagation : quelques minutes à quelques heures. HTTPS est ensuite fourni automatiquement par Vercel.
Valeurs à revérifier dans Vercel → projet doctasens-ai → Settings → Domains si elles ont changé.

## 1. Installer et se connecter (une fois)

```powershell
npm install -g vercel          # installe la CLI
vercel --version               # vérifie l'installation
vercel login                   # ouvre le navigateur pour se connecter
vercel whoami                  # compte connecté
```

## 2. Lier le projet (une fois, depuis le dossier frontend)

```powershell
cd frontend
vercel link                    # crée ou choisit le projet Vercel « doctasens-ai » ; écrit .vercel/ (ignoré par Git)
vercel project ls              # liste vos projets
```

Dans le tableau de bord Vercel : *Settings → General → Root Directory* = `frontend` si vous liez depuis la racine du dépôt.

## 3. Variables d'environnement

L'interface n'a besoin d'aucune variable : elle appelle `/api/v1`, que Vercel redirige vers l'API.
Seulement si l'API doit être appelée directement (sans la redirection) :

```powershell
vercel env add VITE_API_BASE production      # ex. https://api.filewitai.zirconai.fr/api/v1
vercel env ls                                # liste les variables
vercel env pull .env.local                   # récupère les variables en local (fichier ignoré par Git)
vercel env rm VITE_API_BASE production       # supprime une variable
```

Côté API (sur le serveur, `deploy/.env.prod`) ajoutez l'adresse Vercel aux origines autorisées si l'interface
appelle l'API directement : `DOCUMIND_CORS_ORIGINS=https://filewitai.zirconai.fr`.

## 4. Déployer

```powershell
cd frontend
vercel build                   # construit en local exactement comme Vercel (facultatif)
vercel                         # déploiement de prévisualisation (URL unique, pour tester)
vercel --prod                  # déploiement de production
vercel deploy --prebuilt --prod   # déploie le résultat de « vercel build »
```

Avec l'intégration GitHub (recommandé) : chaque push sur `main` déploie en production, chaque push sur `dev`
ou une PR crée une prévisualisation. À activer dans *Settings → Git* du projet Vercel.

## 5. Domaine

```powershell
vercel domains add filewitai.zirconai.fr      # ajoute le domaine au projet
vercel domains inspect filewitai.zirconai.fr  # enregistrements DNS à créer chez votre registrar
vercel domains ls
vercel certs ls                                 # certificats HTTPS (automatiques)
```

DNS habituel : `CNAME filewitai → cname.vercel-dns.com` (sous-domaine) ; l'API reste sur son propre
sous-domaine, par exemple `api.filewitai.zirconai.fr → IP du serveur`.

## 6. Suivre et revenir en arrière

```powershell
vercel ls                      # derniers déploiements
vercel inspect <url>           # détail d'un déploiement
vercel logs <url>              # journaux
vercel promote <url>           # remet un déploiement en production
vercel rollback                # revient au déploiement de production précédent
vercel remove <url>            # supprime un déploiement de prévisualisation
```

## Rappels

- Ne mettez jamais de clé (IA, base de données, SMTP) dans une variable `VITE_*` : elles sont visibles dans le navigateur.
- Les clés restent côté serveur (`deploy/.env.prod`) ou dans l'application (écrans Pilote).
- Aucun déploiement en production sans votre accord explicite.
