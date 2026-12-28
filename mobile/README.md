# Doctasens AI, application mobile (iOS et Android)

Application Expo / React Native. On s'y connecte avec le compte du site (mot de passe, Google ou Microsoft) pour consulter,
rechercher, photographier et déposer des documents, traiter ses tâches et interroger Lina. Elle sert surtout à **valider les
connexions au site**.

## Validation des connexions

1. La première connexion dans l'application associe le téléphone au compte.
2. Ensuite, chaque connexion au site (mot de passe, Google, Microsoft) affiche un nombre et attend. Aucune session n'existe à ce stade.
3. Le téléphone reçoit une alerte. La personne choisit le bon nombre parmi trois et confirme avec Face ID, son empreinte ou son code.
4. Le site s'ouvre. Un refus, un mauvais nombre ou deux minutes d'attente ferment la demande.

Un nouveau téléphone doit être accepté depuis un téléphone déjà associé. Une personne qui n'a pas installé l'application se connecte
comme avant. **Téléphone perdu** : *Utilisateurs → Dissocier le téléphone* (administrateur), le même bouton dans Pilot, ou
`python -m app.cli reset-devices --email …` sur le serveur. Règles détaillées : [`docs/SECURITY.md`](../docs/SECURITY.md).

## Développer

```bash
cd mobile
npm install
cp .env.example .env.local     # adresse de l'API de développement
npx expo start --clear         # --clear après tout changement d'adresse : Metro garde l'ancienne en cache
npm run lint && npm test
```

Sans `.env.local`, l'application vise la production. Expo Go suffit pour les écrans, mais pas pour les alertes ni pour la connexion
Google / Microsoft : utilisez alors une compilation (`npx eas-cli build --profile preview`).

| Fichier | Rôle |
|---|---|
| `src/api.ts` | appels à l'API, renouvellement de session, stockage du jeton |
| `src/signin.ts` | connexion, association du téléphone, Google / Microsoft (PKCE) |
| `src/Approvals.tsx` | demandes de connexion à valider |
| `src/identity.ts` | Face ID, empreinte ou code du téléphone |
| `src/en.ts` | textes anglais (le texte français sert de clé) |

## Publier

Voir [`store/PUBLICATION.md`](store/PUBLICATION.md) : comptes à ouvrir, commandes, textes des fiches et réponses aux questionnaires.
