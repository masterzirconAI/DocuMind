# Publier sur l'App Store et Google Play

## 1. Comptes à ouvrir (par ZirconAI)

- [ ] **Expo** (https://expo.dev) : compile les deux applications sans Mac et relaie les alertes.
- [ ] **Apple Developer Program**, compte *Organisation* : abonnement annuel, numéro D-U-N-S demandé.
- [ ] **Google Play Console**, compte *Organisation* : paiement unique. Un compte *personnel* récent doit d'abord faire tester
      l'application par au moins 12 personnes pendant 14 jours d'affilée
      ([règle Google](https://support.google.com/googleplay/android-developer/answer/14151465?hl=fr)).
- [ ] **Firebase**, projet gratuit : nécessaire aux alertes Android.

`fr.zirconai.doctasens` est l'identifiant des deux applications. Il devient définitif à la première publication : changez-le avant dans
`app.config.ts` si besoin.

## 2. Mettre le serveur à jour d'abord

L'application a besoin de la version de l'API livrée avec elle, migration **0047** comprise (`alembic upgrade head`, ou
`supabase/migrations/20261228000100_…sql`). **Appliquez la migration avant de déployer l'API** : la nouvelle version lit une colonne
ajoutée à `user_sessions`, et sans elle plus personne ne peut se connecter.

L'API doit pouvoir joindre `https://exp.host` pour envoyer les alertes. Sans cela tout fonctionne, mais la demande n'apparaît
qu'en ouvrant l'application.

## 3. Relier le projet et compiler

```bash
cd mobile
npm install
npx eas-cli login
npx eas-cli init                                   # affiche l'identifiant du projet
npx eas-cli env:create --environment production --name EAS_PROJECT_ID --value <identifiant> --visibility plaintext
npx eas-cli env:create --environment production --name EXPO_OWNER --value <compte-expo> --visibility plaintext
# google-services.json vient de Firebase (application Android fr.zirconai.doctasens)
npx eas-cli env:create --environment production --name GOOGLE_SERVICES_JSON --type file --value ./google-services.json --visibility secret
npx eas-cli credentials                            # Android : clé Firebase (FCM V1) ; iOS : clé de notification
npx eas-cli build --profile production --platform all
```

Refaites les trois `env:create` avec `--environment preview` pour des versions de test installables directement
(`npx eas-cli build --profile preview --platform android` donne un APK).

## 4. Envoyer aux magasins

```bash
npx eas-cli submit --profile production --platform ios       # arrive dans TestFlight
npx eas-cli submit --profile production --platform android   # arrive en test interne, en brouillon
```

Pour Android, créez d'abord l'application dans la Play Console, puis confiez à Expo la clé d'un compte de service Google
(`npx eas-cli credentials --platform android`).
Testez sur un vrai iPhone et un vrai Android avant de demander la validation (liste au § 7).

## 5. Fiche

**Nom** : Doctasens AI
**Sous-titre (30 caractères max.)** : GED intelligente et sécurisée
**Catégorie** : Professionnel / Business
**Description courte (Google, 80 max.)** : Vos documents, vos validations et vos connexions, en sécurité dans votre poche.

**Description**

> Doctasens AI est la GED intelligente de votre entreprise. L'application mobile s'utilise avec votre compte Doctasens AI.
>
> • Validez vos connexions au site d'un geste, avec Face ID ou votre empreinte
> • Photographiez ou importez un document : il est lu et classé automatiquement
> • Retrouvez un document par son titre ou son contenu
> • Approuvez ou rejetez les documents qui vous attendent
> • Interrogez vos documents avec Lina, qui cite ses sources
>
> Un compte fourni par votre organisation est nécessaire.

**Mots-clés (Apple, 100 max.)** : GED,documents,scan,OCR,facture,validation,archivage,workflow,entreprise,IA
**Assistance** : https://doctasensai.zirconai.fr/faq
**Confidentialité** : une page de politique de confidentialité est exigée par les deux magasins. `/securite-rgpd` présente la sécurité,
mais n'en est pas une : **il faut en publier une** (données traitées, durées, sous-traitants dont Expo, Apple et Google pour les alertes, droits, contact).

## 6. Questionnaires

| Question | Réponse |
|---|---|
| Compte de test pour les validateurs | **Obligatoire.** Un compte dédié avec quelques documents fictifs, sans téléphone associé : chaque validateur utilise un autre appareil, donc dissociez le téléphone du compte avant chaque envoi. |
| Données collectées | Nom, e-mail, documents et photos déposés, identifiant de l'appareil. Liées à la personne, pour le fonctionnement seulement. Ni publicité ni suivi. |
| Chiffrées en transit | Oui |
| Suppression du compte | L'application ne crée pas de compte : ils sont gérés par l'organisation. Indiquez à Google une adresse où demander la suppression. |
| Chiffrement (Apple) | Seulement celui du système (déjà déclaré dans l'application) |
| « Se connecter avec Apple » | Exception des applications d'entreprise qui utilisent un compte professionnel existant (règle 4.8). À justifier dans les notes si Google / Microsoft est activé. |
| Public | Professionnels, 18 ans et plus |

## 7. À vérifier sur de vrais téléphones

- [ ] Alerte reçue application fermée, puis validation avec Face ID ou empreinte
- [ ] Connexion Google et Microsoft, aller et retour vers l'application
- [ ] Photo d'un document, import d'un PDF de plus de 5 Mo, ouverture et partage d'un PDF
- [ ] Verrouillage après une minute en arrière-plan
