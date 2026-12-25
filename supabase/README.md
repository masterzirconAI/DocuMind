# SmartGED sur Supabase

La base SmartGED vit dans un schéma PostgreSQL dédié **`smartged`** :

- il n'est **pas exposé** par l'API de données Supabase (PostgREST) — seul le backend FastAPI y accède ;
- il peut cohabiter sans conflit avec d'autres tables dans le même projet ;
- l'isolation multi-tenant repose sur la Row Level Security (`FORCE RLS`) de chaque table.

## 1. Créer la structure

Cinq migrations, à appliquer dans l'ordre (SQL editor Supabase, `supabase db push` ou MCP) :

| Fichier | Contenu |
|---|---|
| `migrations/20261122000100_smartged_schema.sql` | 39 tables, enums, index, politiques RLS, trigger d'audit append-only, `alembic_version` = `0004` |
| `migrations/20261122000200_smartged_app_role.sql` | rôle `smartged_app` (NOBYPASSRLS), droits, révocation `anon` / `authenticated` |
| `migrations/20261123000300_smartged_knowledge_lina.sql` | rév. `0007` : pgvector (schéma `extensions`), passages indexés, conversations Lina |
| `migrations/20261123000200_smartged_document_splitting.sql` | rév. `0006` : table `document_split_proposals` (RLS forcée) |
| `migrations/20261123000100_smartged_rls_perf_fk_indexes.sql` | rév. `0005` : politiques RLS réécrites avec `(select current_setting(...))` (évaluées une fois par requête), 21 index sur clés étrangères |

Ces fichiers sont générés depuis Alembic (`DOCUMIND_DB_SCHEMA=smartged alembic upgrade head --sql`) : Alembic reste la source de vérité, les migrations suivantes s'appliquent avec `alembic upgrade head`.

## 2. Activer le rôle applicatif (une seule fois, hors Git)

```sql
ALTER ROLE smartged_app WITH LOGIN PASSWORD '<mot-de-passe-fort>';
```

> Ne connectez jamais l'API avec le rôle `postgres` : sur Supabase il contourne la RLS.

## 3. Configurer le backend

Utilisez la chaîne **Session pooler** (port 5432) ou la connexion directe — pas le *Transaction pooler* (6543), incompatible avec les paramètres de session utilisés par la RLS.

```env
DOCUMIND_DATABASE_URL=postgresql+psycopg://smartged_app.<project-ref>:<mot-de-passe>@aws-0-<region>.pooler.supabase.com:5432/postgres
DOCUMIND_DB_SCHEMA=smartged
```

Les migrations futures se lancent avec un rôle propriétaire (`postgres`) :

```bash
DOCUMIND_DATABASE_URL=postgresql+psycopg://postgres.<project-ref>:<mdp>@...:5432/postgres \
DOCUMIND_DB_SCHEMA=smartged alembic upgrade head
```

puis `GRANT` automatiques grâce aux `DEFAULT PRIVILEGES`.

## 4. Premier client

```bash
python -m app.cli create-tenant --name "Mon entreprise" --slug mon-entreprise \
  --admin-email admin@mon-entreprise.com --admin-password '<mdp>'
```

## État du projet `gfndyqtkvfcdmnpugwdk` (23/11/2026)

- Migrations 0001 → 0007 appliquées (43 tables), rôle `smartged_app` créé (login à activer par vous).
- Isolation vérifiée en tant que `smartged_app` : le tenant A voit sa ligne, B ne voit rien de A, sans tenant aucune ligne, écriture inter-tenant bloquée, audit immuable.
- Advisors sécurité : aucun problème. Advisors performance : seuls des avis « index pas encore utilisé » (base vide).

## Mise à jour du 24/12/2026

- Révisions 0035 → 0041 appliquées (`migrations/20261224000100_smartged_demo_sso_users_announcements.sql`) : démo 3 jours, domaines autorisés, SSO Google/Microsoft (plateforme et par organisation), stockage par organisation, gestion des utilisateurs (verrouillage, licences, imports), annonces.
- 96 tables dans `smartged`, RLS forcée sur les tables d'organisation, droits accordés à `smartged_app`, advisors sécurité : aucun problème.

## Mise à jour du 25/12/2026

- Révisions 0042 → 0043 appliquées (`migrations/20261225000100_smartged_risks_rag.sql`) : gestion des risques par métier, journal d'usage du moteur RAG.
- 100 tables dans `smartged` ; RLS forcée sur les nouvelles tables ; droits `smartged_app` accordés ; advisors sécurité : aucun problème.
