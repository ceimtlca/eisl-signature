# Activer Microsoft 365 ultérieurement

Aucune clé Microsoft n'est nécessaire au déploiement pilote. Les changements suivants concernent uniquement le service Docker EISL Signature. Ne pas réutiliser les secrets CEI et ne jamais les publier sur GitHub ni les transmettre dans la conversation.

## 1. Activer Entra ID en gardant les courriels simulés

Dans le centre d'administration Microsoft Entra, créer une inscription d'application dédiée à EISL, avec comptes du seul tenant de l'organisation. Ajouter une plateforme **Web** et l'URI exacte :

```text
https://signature-test.apps-ceimtl.cloud/auth/callback
```

Noter l'ID du tenant, l'ID du client, un secret client et l'ID objet (OID) du premier administrateur dans **Utilisateurs**. L'OID n'est ni son adresse courriel ni l'ID de l'inscription d'application. L'adaptateur présent prend un secret client ; une évolution vers un certificat ou une identité fédérée est à prévoir selon les exigences d'exploitation de l'organisation.

Dans le terminal Hostinger :

```bash
cd /opt/eisl-signature-demo/eisl-signature-github
bash scripts/sauvegarder.sh
nano .env
```

Renseigner les valeurs réelles dans `.env` :

```dotenv
PUBLIC_URL=https://signature-test.apps-ceimtl.cloud
AUTH_MODE=entra
GRAPH_ENABLED=0
MS_TENANT_ID=ID_TENANT_UUID
MS_CLIENT_ID=ID_CLIENT_UUID
MS_CLIENT_SECRET=VALEUR_DU_SECRET
BOOTSTRAP_ADMIN_OID=OID_ADMIN_UUID
```

Conserver les lignes de volume et de proxy déjà présentes. Le proxy est détecté automatiquement lorsque FORWARDED_ALLOW_IPS est vide. Si le secret contient des caractères spéciaux, respecter la syntaxe des fichiers `.env` Docker Compose ; ne pas le saisir dans une commande shell. Garder les permissions 600.

Pour conserver les dossiers du compte administrateur pilote, arrêter EISL Signature puis associer ce compte, en remplaçant `OID_ADMIN_UUID` :

```bash
docker compose -p eisl-signature-demo -f docker-compose.yml stop eisl-signature-web
docker compose -p eisl-signature-demo -f docker-compose.yml run --rm --no-deps --label traefik.enable=false eisl-signature-web python manage.py bind-admin --oid OID_ADMIN_UUID
docker compose -p eisl-signature-demo -f docker-compose.yml up -d --no-deps --no-build --pull never --wait --wait-timeout 90 eisl-signature-web
```

Lancer chaque étape seulement si la précédente réussit. La commande d'association doit réussir avant le redémarrage : elle conserve l'identifiant interne `admin-demo` (et donc les dossiers), associe son OID, désactive **tous les autres comptes**, puis révoque les anciennes sessions. Ce sont des comptes créés dans un pilote sans identité vérifiée : leur réactivation doit être décidée par l'administrateur authentifié, avec un OID vérifié. Le compte pilote public ne peut plus se connecter par `/api/login` en mode Entra.

Si le volume est neuf, le premier administrateur est créé avec `BOOTSTRAP_ADMIN_OID` ; l'association détecte ce compte. Pour une exploitation réelle après des essais publics, utiliser de préférence un nouveau nom de volume préfixé `eisl-signature_` dans `EISL_DATA_VOLUME`, en conservant l'ancien volume et ses sauvegardes. Les réglages de services devront alors être recréés.

Tester connexion, déconnexion, compte non inscrit, compte révoqué et accès multiservices. Le SSO respecte les politiques du tenant ; aucun mot de passe supplémentaire EISL n'est ajouté. À ce stade, Graph reste désactivé : préparation, liens manuels et signatures fonctionnent avec courriels/archivage simulés.

## 2. Configurer les envois et l'archivage Graph

Avec l'administrateur Microsoft 365 :

1. Définir les boîtes autorisées à expédier les invitations et les notifications. L'adaptateur utilise un accès applicatif et `/users/{adresse}/sendMail`, pas le jeton personnel de l'employé. Faire limiter les droits aux boîtes nécessaires via le mécanisme Exchange approprié ; ne pas ajouter un consentement global qui annulerait le périmètre choisi.
2. Définir les sites/bibliothèques SharePoint autorisés, avec permissions sélectionnées et attribution explicite en écriture aux seules ressources requises, par exemple `Sites.Selected` avec droits accordés au site cible. Le seul consentement au scope ne donne pas accès au site.
3. Dans **Administration > Services**, renseigner l'adresse expéditrice, l'ID de bibliothèque (`drive`) et l'ID du dossier racine de chaque service. Dans **Paramètres**, choisir le mode d'expédition partagé, individuel ou hybride. Toute adresse choisie doit être autorisée côté Exchange.
4. Vérifier les droits SharePoint des employés et des anciens responsables : ils ne sont pas recalculés automatiquement par ce pilote.

Une fois ces ressources de recette prêtes, modifier seulement `.env` :

```dotenv
AUTH_MODE=entra
GRAPH_ENABLED=1
```

Puis recréer le seul service EISL Signature :

```bash
docker compose -p eisl-signature-demo -f docker-compose.yml up -d --no-deps --no-build --pull never --wait --wait-timeout 90 eisl-signature-web
```

Graph est volontairement refusé au démarrage si `AUTH_MODE=pilot`. Les tâches **Simulé** restent simulées et les anciennes demandes simulées gardent ce mode. Créer une **nouvelle demande** avec des destinataires de recette pour tester le vrai envoi ; ne pas réutiliser une ancienne simulation pour déclencher des courriels.

Le flag active le traitement des courriels et des archives. Tester les deux intégrations : invitation reçue, signature, copie finale, archive et droits, panne SharePoint, reprise et résultats incertains d'envoi. Les courriels au résultat incertain passent en **À vérifier**, sans relance automatique aveugle ; vérifier la boîte avant toute relance manuelle. `202 Accepted` Graph ne prouve pas la réception finale du message.

Les pièces jointes finales sont limitées dans cette version à 2,2 Mo au total par courriel. Au-delà, la tâche demande une intervention : la remise sécurisée des gros PDF doit être développée avant l'usage client concerné.

## 3. Sauvegardes et retour à la simulation

Conserver la base, les fichiers et `secret.key` ensemble, dans des sauvegardes protégées et chiffrées hors VM. Tester la restauration dans un volume distinct. Les archives créées par `scripts/sauvegarder.sh` sont locales et non chiffrées : ne pas les transférer telles quelles.

Pour désactiver les appels Graph, remettre `GRAPH_ENABLED=0` puis recréer uniquement le service V2. Ne pas remettre `AUTH_MODE=pilot` sur une base contenant des données réelles : cela rouvrirait les comptes sans contrôle d'identité.

Références : [Inscription Entra](https://learn.microsoft.com/en-us/entra/identity-platform/quickstart-register-app), [Configuration MSAL](https://learn.microsoft.com/entra/identity-platform/msal-client-application-configuration), [Accès applicatif Exchange](https://learn.microsoft.com/en-us/exchange/permissions-exo/application-rbac), [Permissions SharePoint sélectionnées](https://learn.microsoft.com/graph/permissions-selected-overview), [Graph sendMail](https://learn.microsoft.com/en-us/graph/api/user-sendmail).
