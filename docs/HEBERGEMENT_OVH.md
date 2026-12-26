# Héberger Doctasens AI entièrement chez OVHcloud

Tout tourne sur un VPS OVH : interface, API, traitements (OCR, IA, imports), planificateur, Redis, HTTPS automatique.
Le domaine `doctasensai.zirconai.fr` (DNS OVH) pointe directement sur ce VPS. La base de données est au choix :
Supabase (déjà prête, `deploy/.env.prod` actuel) ou PostgreSQL sur le VPS (voir « Base de données sur le VPS »).

## Solution retenue (27/12/2026) : API sur le serveur Windows existant (0 €)

Le serveur Windows de l'hébergeur (IP publique `155.117.100.137`, celui où tourne déjà DocuMind en local) héberge l'API
de production dans WSL `Ubuntu-24.04` avec Docker ; le site reste sur Vercel.

1. Chez OVH : enregistrement **A** `api.doctasensai` → `155.117.100.137`.
2. Sur le serveur : double-clic sur **`Installer-API-Ce-Serveur.bat`** (droits administrateur demandés). Il installe Docker
   dans WSL, démarre l'API (Supabase, `deploy\.env.prod`, `API_DOMAIN`), ouvre les ports 80/443 du pare-feu Windows,
   les redirige vers WSL et crée la tâche planifiée « Doctasens AI - API » qui redémarre tout au démarrage du serveur.
3. Si l'hébergeur a un pare-feu dans son espace client, y ouvrir aussi 80 et 443. Si IIS occupe le port 80, l'arrêter.

Relancer le même fichier pour chaque mise à jour.

## Option gratuite (0 €) : API sur Oracle Cloud « Always Free »

Site sur Vercel (gratuit), base sur Supabase (gratuit), IA via les modèles gratuits d'OpenRouter, et l'API sur un
serveur Oracle Cloud gratuit sans limite de durée. Depuis juin 2026, l'offre Always Free donne 2 cœurs Arm et 12 Go de
mémoire (forme `VM.Standard.A1.Flex`), suffisant pour démarrer. DNS : `api.doctasensai` (A) → IP du serveur, chez OVH.

1. Créer un compte sur https://cloud.oracle.com/free (région **France Central (Paris)** ou **Marseille**, définitive).
   Une carte bancaire est demandée pour vérifier l'identité ; rien n'est débité tant que vous restez sur les ressources
   « Always Free » (ne cliquez pas sur « Upgrade »).
2. *Compute → Instances → Create* : image **Ubuntu 24.04**, forme **Ampere VM.Standard.A1.Flex**, **2 OCPU / 12 Go**,
   cochez « Assign a public IPv4 address », téléchargez la **clé privée SSH** proposée. Si Oracle répond « Out of capacity »,
   réessayez plus tard ou dans un autre domaine de disponibilité.
3. *Networking → Virtual cloud networks → (votre VCN) → Security Lists → Default* : ajoutez deux règles d'entrée
   TCP depuis `0.0.0.0/0`, ports **80** et **443**.
4. Chez OVH : enregistrement **A** `api.doctasensai` → IP publique de l'instance.
5. Double-cliquez `Installer-Serveur-OVH.bat` : IP, utilisateur `ubuntu`, chemin de la clé privée téléchargée.
   Le script ouvre aussi les ports dans le pare-feu interne de l'image Oracle et construit les images pour Arm.

## Variante retenue (26/12/2026) : site sur Vercel, API sur le VPS OVH

Rien ne change pour le site (Vercel, `doctasensai.zirconai.fr`). Le VPS ne fait tourner que l'API et ses traitements,
à l'adresse `api.doctasensai.zirconai.fr` ; Vercel lui transmet les appels `/api/*` (`frontend/vercel.json`).

- `deploy\.env.prod` : `DOMAIN=doctasensai.zirconai.fr` (adresse du site, pour les liens des e-mails) et
  `API_DOMAIN=api.doctasensai.zirconai.fr` (adresse servie par le VPS, certificat HTTPS automatique).
- DNS chez OVH : **ajoutez** un enregistrement **A** `api.doctasensai` → IP du VPS. **Gardez** le CNAME `doctasensai` (Vercel).
- Installation : étapes 1 et 2 ci-dessous, sans l'étape 3.

## 1. Commander le VPS (espace client OVHcloud)

- Modèle conseillé : **VPS-2** (4 vCores, 8 Go, 75 Go NVMe). VPS-1 (4 Go) est trop juste pour l'OCR et l'IA.
- Localisation : France (Gravelines, Roubaix ou Strasbourg) pour le RGPD.
- Système : **Ubuntu 24.04**.
- Accès : le mot de passe de l'utilisateur `ubuntu` arrive par e-mail (ou ajoutez votre clé SSH publique).

## 2. Installer depuis votre PC

Double-cliquez **`Installer-Serveur-OVH.bat`** (à la racine du projet), saisissez l'adresse IP du VPS et
l'utilisateur (`ubuntu`). Le mot de passe est demandé par SSH dans la fenêtre. Le script :

1. copie `deploy\.env.prod` sur le serveur (jamais affiché) ;
2. installe Docker, le pare-feu (22, 80, 443), un fichier d'échange de 4 Go ;
3. récupère le code depuis GitHub dans `/opt/documind` ;
4. télécharge les images publiées par la CI, ou les construit sur le serveur ;
5. démarre l'application et vérifie que l'API répond.

Relancez le même fichier pour chaque mise à jour.

## 3. DNS chez OVH

*Web Cloud → Noms de domaine → zirconai.fr → Zone DNS* :

- **supprimez** le CNAME `doctasensai` (Vercel) ;
- **ajoutez** un enregistrement **A** : sous-domaine `doctasensai` → adresse IP du VPS.

Le certificat HTTPS est obtenu automatiquement dès que le DNS pointe sur le VPS (quelques minutes).
Le projet Vercel `doctasens-ai` n'est alors plus utilisé ; il peut être supprimé dans Vercel.

## 4. Première connexion

https://doctasensai.zirconai.fr — compte Pilote `yassine.elhif@zirconai.fr`, mot de passe initial dans
`deploy\pilot-initial.secret.txt` (changement demandé à la première connexion). Ensuite : clé OpenRouter
(Pilote → OpenRouter) et e-mail (Pilote → E-mail).

## Base de données sur le VPS (au lieu de Supabase)

Dans `deploy\.env.prod`, remplacez la section base de données par :

```
DOCUMIND_DATABASE_URL=postgresql+psycopg://documind:<mot de passe>@db:5432/documind
POSTGRES_PASSWORD=<le même mot de passe>
RUN_MIGRATIONS=true
DOCUMIND_DB_SCHEMA=
DOCUMIND_DB_STARTUP_OPTIONS=true
```

puis relancez `Installer-Serveur-OVH.bat` : PostgreSQL + pgvector démarre sur le VPS, les migrations s'appliquent,
et une sauvegarde quotidienne (03:15, `deploy/backup.sh`) est programmée. Pensez aussi à l'option de sauvegarde OVH du VPS.

## Commandes utiles sur le serveur

```
cd /opt/documind
sudo docker compose -f docker-compose.prod.yml --env-file .env.prod ps          # état
sudo docker compose -f docker-compose.prod.yml --env-file .env.prod logs -f api # journaux de l'API
sudo DOCUMIND_TAG=<sha> ./deploy/update.sh                                      # revenir à une version
```
