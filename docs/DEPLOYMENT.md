# Guide de déploiement — DocuMind AI

Deux chemins, le même code :

| | **A. Serveur unique (recommandé pour démarrer)** | **B. Cloud managé (Azure Container Apps…)** |
|---|---|---|
| Machine | 1 VPS Linux (4 vCPU / 8 Go, 80 Go disque) | Services managés |
| Base | Supabase (projet `gfndyqtkvfcdmnpugwdk`, schéma `smartged`) ou PostgreSQL intégré | Supabase ou Azure PostgreSQL Flexible |
| Fichiers | Volume Docker (sauvegardé) ou S3 | Blob / S3 |
| HTTPS | Caddy (Let's Encrypt automatique) | Ingress du fournisseur |

Les images sont construites par GitHub Actions à chaque push sur `main` ou `dev` et publiées sur
`ghcr.io/masterzirconai/documind-api` et `ghcr.io/masterzirconai/documind-web` (tags `main`, `dev`, et le SHA du commit).

## Architecture d'exécution

```
Internet ──► caddy (443, TLS) ──► web (nginx, front React) ──/api──► api (FastAPI, 2 workers)
                                                                     │
                       worker (Celery : OCR, IA, e-mails, webhooks) ─┤── redis (file + verrous)
                       beat   (Celery : connecteurs, relances, SLA) ─┘
                                                                     └── PostgreSQL (Supabase, RLS)
```

Un seul conteneur `beat` doit tourner. Les workers se multiplient librement.

## A. Serveur unique — pas à pas

### 1. Préparer le serveur
```bash
# Ubuntu 24.04 : Docker + plugin compose
curl -fsSL https://get.docker.com | sh
sudo git clone https://github.com/masterzirconAI/DocuMind.git /opt/documind && cd /opt/documind
```
Créer un enregistrement DNS `A` (ex. `ged.votre-domaine.fr`) vers l'IP du serveur, ports 80/443 ouverts.

Si le dépôt ou les images sont privés : `echo <token GitHub read:packages> | docker login ghcr.io -u <utilisateur> --password-stdin`.

### 2. Base de données (Supabase)
Le schéma est déjà à jour (révision 0019, RLS forcée, advisors propres) et le rôle `smartged_app` a son `search_path`.
Il reste **une action de votre part**, dans Supabase › SQL Editor (le mot de passe ne transite jamais par le chat ni par Git) :
```sql
ALTER ROLE smartged_app WITH LOGIN PASSWORD 'un-mot-de-passe-long-et-unique';
```
Puis récupérer l'URL **Session pooler** (Supabase › Connect) et remplacer l'utilisateur par `smartged_app.<project-ref>`.

> Ne jamais connecter l'application avec `postgres` : ce rôle contourne la RLS. Les migrations futures sont appliquées
> à part (rôle privilégié / outil Supabase), d'où `RUN_MIGRATIONS=false`.

Alternative sans Supabase : PostgreSQL intégré (`--profile localdb`, `RUN_MIGRATIONS=true`).

### 3. Configuration
```bash
cp deploy/.env.prod.example .env.prod
./deploy/generate-secrets.sh .env.prod        # remplit les clés et le mot de passe du premier compte Pilote (affiché une fois)
nano .env.prod                                # DOMAIN, base, SMTP, administrateur initial
chmod 600 .env.prod
```
Obligatoire : `DOMAIN`, `DOCUMIND_SECRET_KEY`, `DOCUMIND_ENCRYPTION_KEY` (chiffre les clés IA des organisations — **à sauvegarder**, sa perte rend ces clés illisibles), `DOCUMIND_DATABASE_URL`.
Recommandé : SMTP (sinon les e-mails ne partent pas — l'application l'indique clairement), administrateur initial.

### 4. Démarrer
```bash
./deploy/update.sh
```
Le script télécharge les images, démarre `api`, `worker`, `beat`, `web`, `caddy`, `redis`, attend que
`/api/v1/health/ready` réponde et affiche l'état (base, Redis, OCR, stockage, e-mail).
Ouvrir `https://ged.votre-domaine.fr`, se connecter avec le compte Pilote initial (`yassine.elhif@zirconai.fr` par défaut,
mot de passe affiché par `generate-secrets.sh`), changer ce mot de passe, puis **retirer**
`DOCUMIND_BOOTSTRAP_ADMIN_*` de `.env.prod`. Aucun mot de passe par défaut n'est livré dans le code.

### 5. Après le premier démarrage
1. Console Pilote › créer les organisations, leurs packs et leurs administrateurs.
2. Pilote › Licences & facturation › saisir la grille de prix des modules.
3. Dans chaque organisation : Administration › Intelligence IA › saisir la clé du fournisseur (jamais dans le chat).
4. Optionnel : connecteur boîte e-mail (Administration › Intégrations).

### Mises à jour, retour arrière
```bash
./deploy/update.sh                       # dernière version du tag configuré (main)
DOCUMIND_TAG=<sha> ./deploy/update.sh    # revenir à une version précise
```
Ou depuis GitHub : Actions › **Deploy** › Run workflow (secrets `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`, `DEPLOY_PATH`).

### Sauvegardes
```bash
sudo crontab -e
30 2 * * * /opt/documind/deploy/backup.sh /var/backups/documind
```
Sauvegarde le volume des documents (et la base intégrée si utilisée), rétention 14 jours. Avec Supabase, activer le PITR
dans le projet. Copier aussi `.env.prod` (contient la clé de chiffrement) dans un coffre.

### Antivirus
`DOCUMIND_CLAMAV_HOST=clamav` dans `.env.prod` : `update.sh` ajoute alors le profil `antivirus` (≈ 1,5 Go de RAM).

## B. Cloud managé

Mêmes images, mêmes variables. Trois services à partir de l'image API (`api`, `worker`, `beat` — commande = rôle),
le front (`documind-web`) derrière l'ingress, Redis managé, stockage `s3` ou `azure_blob`.
Sur Azure : Container Apps (scale du worker sur la longueur de la file Redis), Key Vault pour les secrets,
Application Insights pour les logs JSON.

## Contrôles

| Vérification | Commande |
|---|---|
| Santé | `curl https://<domaine>/api/v1/health/ready` |
| Journaux | `docker compose -f docker-compose.prod.yml --env-file .env.prod logs -f api worker beat` |
| File de traitement | Administration › Traitements, ou Pilote › Événements & logs |

## Environnements

| Env | `DOCUMIND_ENVIRONMENT` | Notes |
|---|---|---|
| DEV | `dev` | `docker compose up --build` (fichier `docker-compose.yml`) |
| TEST | `test` | CI GitHub Actions (PostgreSQL + pgvector, Redis) |
| PROD | `prod` | `docker-compose.prod.yml` — clé secrète obligatoire, cookies sécurisés, HSTS |
