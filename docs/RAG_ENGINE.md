# Moteur RAG configurable

Couche ajoutée par-dessus l'existant (Lina, recherche hybride, index de connaissances). **Désactivé par défaut.**
Désactivé, ou refusé par une organisation, il laisse Lina et la recherche se comporter exactement comme avant :
fournisseurs IA de l'organisation, réglages historiques.

## Où le régler

- **Pilote → Moteur RAG** (`/platform/rag`) :
  - activation générale ;
  - fournisseurs : OpenAI, Anthropic, Azure OpenAI, Gemini, Ollama, et tout service compatible OpenAI ;
  - fournisseur par défaut et fournisseur de secours ;
  - embeddings, réglés séparément ;
  - recherche ;
  - supervision.
- **Administration → Intelligence IA**, côté organisation : utiliser ou non le moteur de la plateforme, et ajuster
  le top-K, le seuil, les citations et les métadonnées.

## Composants

| Rôle | Fichier |
|---|---|
| Configuration (réglages, registre des fournisseurs, surcharges par organisation, vue effective) | `backend/app/rag/config.py` |
| Orchestration (génération avec secours journalisé, embeddings par lots avec contrôle des dimensions, reclassement lexical, flux SSE) | `backend/app/rag/orchestrator.py` |
| Journal d'usage : requêtes, tokens, latence, coût estimé, erreurs, **sans contenu de document** | `backend/app/models/rag.py`, migration `0043_rag_engine.py` |
| API Pilote, organisation, requête | `backend/app/api/v1/routers/rag.py` |
| Intégration à l'existant, active seulement quand le moteur est actif | `knowledge_service.index_document / retrieve / stats`, `lina_service`, routeur Lina |
| Interfaces | `frontend/src/pages/PilotRagPage.tsx`, `frontend/src/features/ai/TenantRagPanel.tsx` |

Les adaptateurs de fournisseurs sont ceux de `app/ai/providers.py`, une interface commune. Ollama passe par le mode
compatible OpenAI.

## API

- `GET|PUT /api/v1/platform/rag/settings`
- `PUT /api/v1/platform/rag/providers`
- `DELETE /api/v1/platform/rag/providers/{id}`
- `POST /api/v1/platform/rag/providers/{id}/test`
- `GET /api/v1/platform/rag/monitoring`
- `POST /api/v1/platform/rag/reindex`
- `GET|PUT /api/v1/rag/tenant-settings`, réservé à l'administrateur de l'organisation
- `POST /api/v1/rag/query` : réponse sourcée, sans état, limitée à 30 requêtes par minute et par utilisateur
- `GET /api/v1/rag/indexing/status`

Aucune route existante n'a changé de contrat.

## Sécurité

- **Isolation entre organisations** :
  - la RLS s'applique ;
  - la recherche passe toujours par `visible_documents()`, qui applique les droits par type de document ;
  - un passage non autorisé n'est jamais envoyé au modèle.
- **Secrets** : clés chiffrées (Fernet), jamais renvoyées au navigateur ni écrites dans les journaux.
- **Injection de prompt** :
  - le contenu des documents est neutralisé et borné ;
  - il est placé dans le message utilisateur, jamais dans le prompt système ;
  - les citations sont vérifiées contre les passages réellement fournis.
- **Bascule de fournisseur** : toujours journalisée (ligne `fallback`) ; jamais au milieu d'une réponse en flux.

## Embeddings

Chaque vecteur porte le nom de son espace : `rag:<fournisseur>:<modèle>`. Changer de fournisseur, de modèle ou de
dimensions incrémente le numéro d'espace vectoriel et lance une réindexation en arrière-plan. Les anciens vecteurs ne
sont jamais mélangés aux nouveaux.

## Variables d'environnement

Aucune nouvelle variable. Tout se règle dans l'interface du Pilote.

## Tests

`backend/tests/test_rag_engine.py`, avec des fournisseurs simulés. Le test couvre :

- l'état désactivé par défaut ;
- le registre des fournisseurs et ses validations ;
- le test de connexion ;
- l'activation ;
- l'indexation dans l'espace du moteur ;
- les réponses sourcées et les citations vérifiées ;
- l'isolation entre organisations ;
- la bascule journalisée vers le secours ;
- Lina passant par le moteur ;
- la supervision ;
- les surcharges et le retrait d'une organisation ;
- la suppression interdite d'un fournisseur utilisé ;
- le retour au comportement historique quand le moteur est désactivé.

La suite complète passe : 175 tests.

## Limites

- Le reclassement est lexical. Il n'y a pas encore de modèle de reranking dédié.
- Le coût affiché est une estimation, calculée à partir des prix saisis pour chaque fournisseur.
- Aucun essai n'a encore été fait avec de vraies clés.
- Les réponses du moteur ne consomment pas les crédits IA de l'organisation : elles sont facturées par la plateforme.
