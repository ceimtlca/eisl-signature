# EISL Signature — prototype

Prototype de préparation de dossiers PDF : champs, un à trois signataires, modèles, brouillons et suivi simulé. Les données restent dans le navigateur. Les courriels, signatures PDF finales, comptes Microsoft 365 et archivage SharePoint restent à développer. Utiliser uniquement des PDF fictifs.

L'accès web est public, sans compte ni mot de passe, conformément au choix actuel pour les essais. L'adresse prévue est `https://signature-test.apps-ceimtl.cloud/`.

## Déploiement GitHub vers Hostinger

Le dépôt contient le `Dockerfile` et `docker-compose.yml` à sa racine. Le Dockerfile copie uniquement le prototype et la configuration Nginx dans une image dédiée. Aucun fichier client, secret ou document Word n'est nécessaire au déploiement.

Le parcours prévu ne nécessite pas de connexion SSH depuis l'ordinateur : publier les fichiers sur GitHub depuis le navigateur, puis cloner le dépôt depuis le terminal web Hostinger en HTTPS. Le dépôt peut être privé ; l'accès au code GitHub est distinct de l'accès public à l'application.

Première installation dans le terminal Hostinger, après remplacement de `COMPTE` par le propriétaire réel du dépôt :

```bash
git clone https://github.com/COMPTE/eisl-signature.git /opt/eisl-signature-demo
bash /opt/eisl-signature-demo/deploy/hostinger/demarrer-eisl.sh
```

Lancer la seconde commande seulement si le clonage a réussi. Le script est prévu pour la première installation : il refuse un projet/réseau EISL existant, vérifie le contexte Docker, construit l'image EISL, teste Nginx sans exposer de route temporaire, puis démarre le seul service EISL. Il compare les états des conteneurs existants et vérifie que la route HTTPS retourne le prototype avec HTTP 200.

Pour un dépôt privé, GitHub peut demander un identifiant et un jeton d'accès lors du clonage HTTPS. Ne pas mettre ce jeton dans l'URL ou dans les fichiers du dépôt. L'application elle-même ne demande aucun mot de passe.

## Existant préservé

- Nouveau projet : `eisl-signature-demo` ; nouveau service : `eisl-signature-web`.
- Nouveau bridge dédié : `eisl-signature-demo_proxy` ; aucun rattachement au réseau CEI.
- Aucun port publié sur la VM, aucun volume partagé avec CEI, aucun socket Docker monté.
- Traefik existant en réseau `host`, entrée `websecure`, certificat wildcard existant ; aucune modification ni relance de Traefik.
- Limites d'exécution : mémoire de 128 Mio, 0,5 CPU, 64 processus, rotation des journaux.

La construction Docker utilise aussi les ressources de la VM ; les limites du service concernent son exécution. La VM et le proxy restent communs à CEI et EISL.

Voir le [guide Hostinger](deploy/hostinger/LISEZ-MOI.md) pour les vérifications, mises à jour et commandes ciblées.

## Validation

Les scripts ont été vérifiés avec `bash -n` sur le poste de préparation. Docker n'y est pas installé : la construction et le test réel doivent être exécutés sur la VM. Après démarrage, vérifier l'affichage du prototype et l'import d'un PDF fictif dans le navigateur. PDF.js est chargé depuis jsDelivr et nécessite une connexion Internet.
