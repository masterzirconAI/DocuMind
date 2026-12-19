# Catalogue des socles DocuMind

Les manifests JSON de ce répertoire décrivent des définitions de référence. Ils ne sont pas des données d'exploitation et leur présence dans le dépôt n'installe rien chez un tenant.

## Socles

- `administration-finance-pme/v1.json`
- `cabinet-comptable/v1.json`
- `transit-transport/v1.json`
- `rh-paie-formation/v1.json`
- `ged-generique/v1.json`

## Contrat de manifeste

Chaque manifeste a un identifiant stable, une version sémantique, une liste de dépendances, des rôles/groupes, des types documentaires, des objets métier, des propriétés, des listes de valeurs, des relations, des workflows et des dashboards. Les codes sont stables et namespacés par socle. Les valeurs de référence proposées sont des schémas de listes, jamais des enregistrements réels.

Le catalogue est la source de référence versionnée. Les modifications client doivent être stockées comme overrides dans la base tenant et ne doivent jamais être réinjectées dans ces manifests.

Les fichiers sont des spécifications initiales; ils ne constituent pas encore un moteur d'installation exécutable. Toute installation doit passer par un plan de changements et une validation explicite.
