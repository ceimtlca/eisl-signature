# Déploiement EISL depuis GitHub sur Hostinger

Préparation locale uniquement : rien n'a été déployé sur la VM par l'assistant. Le dossier initial contenait cinq fichiers, tous lus, dont le cahier des charges et le guide Word. La page HTML est un prototype ; le serveur de signature décrit dans ces documents reste à développer.

## Paramètres confirmés

Les sorties du terminal Hostinger fournies par l'utilisateur confirment :

- Docker Compose v5.1.2.
- Traefik `traefik-ok1i-traefik-1` en réseau `host`, avec provider Docker actif et exposition explicite des services.
- Entrées `web` sur 80 et `websecure` sur 443.
- Certificat présenté pour `signature-test.apps-ceimtl.cloud` couvrant `*.apps-ceimtl.cloud`, valable du 14 décembre 2026 au 14 mars 2027.
- CEI utilise notamment `cei_cei-network` ; aucun de ses conteneurs ne doit être modifié, même ceux déjà arrêtés.
- Lors du contrôle DNS, `admin.apps-ceimtl.cloud` et `signature-test.apps-ceimtl.cloud` pointent vers `185.172.57.241` ; aucun enregistrement AAAA n'a été retourné pour le nom EISL.

## Choix de déploiement

Le code est stocké sur GitHub, puis récupéré dans le terminal web Hostinger par HTTPS. Aucune connexion SSH depuis le PC n'est nécessaire. L'application s'ouvre directement, sans authentification ni mot de passe, selon la demande de l'utilisateur.

L'accès public au prototype autorise toute personne connaissant son URL à ouvrir la page. Les dossiers restent dans le stockage local du navigateur ; ils ne sont pas partagés entre les visiteurs. Ce stockage n'est pas chiffré par l'application et une sauvegarde de la VM ne le sauvegarde pas. Utiliser uniquement des PDF fictifs.

## 1. Créer le dépôt

Créer un dépôt GitHub nommé `eisl-signature`. La visibilité privée convient au code de l'application ; elle n'impose aucune authentification aux visiteurs du site.

L'archive `eisl-signature-github.zip` est préparée pour cet usage : l'extraire sur le PC, puis déposer son contenu dans GitHub avec « uploading an existing file » ou « Add file > Upload files ». Conserver les sous-dossiers. `Dockerfile`, `docker-compose.yml` et `README.md` doivent se trouver à la racine du dépôt, sans répertoire supplémentaire autour.

Le dépôt de déploiement contient uniquement le prototype, ses fichiers Docker et ses guides. Les documents Word du dossier initial et les archives de transfert ne sont pas nécessaires.

## 2. Cloner depuis le terminal Hostinger

Remplacer `COMPTE` par le propriétaire réel du dépôt :

```bash
git clone https://github.com/COMPTE/eisl-signature.git /opt/eisl-signature-demo
```

Git refuse de cloner dans un dossier existant non vide. En cas d'erreur, ne pas effacer ce dossier : examiner son contenu et transmettre le message.

Pour un dépôt privé, saisir l'identifiant GitHub puis un jeton d'accès quand Git le demande. Le jeton utilisé sur la VM peut être limité en lecture au contenu de ce seul dépôt. Ne pas placer le jeton dans l'URL, dans un script ou dans la conversation. Le mot de passe habituel GitHub n'est pas utilisé pour les opérations Git HTTPS.

## 3. Première installation

Après un clonage réussi :

```bash
bash /opt/eisl-signature-demo/deploy/hostinger/demarrer-eisl.sh
```

Ce script :

1. Vérifie le chemin de travail, Docker Compose, le mode hors Swarm et le réseau `host` du Traefik identifié.
2. Refuse un projet, un réseau ou un routage Docker portant déjà les identifiants EISL.
3. Relève les identifiants, états, dates de démarrage et nombres de redémarrages des conteneurs existants.
4. Valide la configuration Compose, puis construit l'image locale `eisl-signature-demo:local` avec les seuls fichiers nécessaires.
5. Vérifie Nginx dans un conteneur temporaire avec `traefik.enable=false`.
6. Démarre uniquement le service `eisl-signature-web`, sur son nouveau réseau `eisl-signature-demo_proxy`.
7. Compare l'état des conteneurs existants et vérifie HTTPS : réponse HTTP 200 et en-tête `X-EISL-Prototype: signature-demo`.

Il ne crée ni compte ni mot de passe et ne demande aucun secret pour l'application. Il ne modifie aucun fichier CEI ou Traefik et ne redémarre aucun conteneur existant. Une erreur pendant le déploiement peut laisser les seuls éléments EISL créés en place ; examiner la sortie avant de relancer.

La VM et Traefik restent des ressources communes. Le build consomme des ressources en dehors des limites d'exécution du service ; le Dockerfile proposé ne lance aucune installation de paquet ni compilation.

## 4. Recette

Ouvrir `https://signature-test.apps-ceimtl.cloud/`. Le prototype doit s'afficher directement. Importer un PDF fictif et vérifier les champs et la navigation. La lecture PDF dépend de PDF.js 4.10.38 et de son worker chargés depuis jsDelivr.

Vérifier que CEI reste accessible normalement et que les conteneurs existants conservent leurs identifiants et dates de démarrage. Aucun port supplémentaire ne doit être publié pour EISL.

Les valeurs par défaut du Compose suffisent pour cette VM. Le fichier `.env.example` documente les paramètres optionnels ; aucun `.env` n'est requis. Le certificat wildcard existant est utilisé sans ajouter de label `tls.certresolver` et sans modifier le magasin TLS global.

## 5. Mises à jour après un premier déploiement réussi

Publier les modifications sur GitHub. Puis, dans le terminal Hostinger :

```bash
cd /opt/eisl-signature-demo
git pull --ff-only
docker compose -p eisl-signature-demo -f /opt/eisl-signature-demo/docker-compose.yml build eisl-signature-web
docker compose -p eisl-signature-demo -f /opt/eisl-signature-demo/docker-compose.yml up -d --no-deps --no-build --pull never --wait --wait-timeout 60 eisl-signature-web
```

Exécuter chaque étape seulement si la précédente a réussi. Ces commandes reconstruisent et remplacent uniquement EISL. Ne pas lancer le script de première installation pour une mise à jour.

Le tag de base Nginx est modifiable via `EISL_NGINX_BASE_IMAGE` ; après validation de l'image, il peut être remplacé par une référence avec digest pour figer la base testée. Les mises à jour de la base doivent être planifiées séparément.

## Diagnostic et arrêt ciblés

```bash
docker compose -p eisl-signature-demo -f /opt/eisl-signature-demo/docker-compose.yml ps
docker compose -p eisl-signature-demo -f /opt/eisl-signature-demo/docker-compose.yml logs --tail=80 eisl-signature-web
```

Pour arrêter uniquement EISL :

```bash
docker compose -p eisl-signature-demo -f /opt/eisl-signature-demo/docker-compose.yml stop eisl-signature-web
```

Aucun nettoyage global n'est nécessaire. Ne pas réinstaller Docker, redémarrer le service Docker ou la VM, relancer CEI/Traefik, utiliser `docker system prune`, `docker network prune`, ou intervenir dans les stacks existantes.

Ne pas partager les sorties complètes de `docker inspect`, les `.env`, les clés ou le stockage ACME : ils peuvent contenir des secrets. `audit-vm.sh` sélectionne seulement les métadonnées et labels de routage utiles.

## Écarts avec le cahier des charges

| Exigence | Fichiers présents |
| --- | --- |
| Préparation de PDF, champs, 1 à 3 signataires | Démonstration dans le navigateur |
| Brouillons, modèles et indicateurs | Stockage navigateur, sans droits ni partage réels |
| Authentification Entra ID et rôles serveur | À développer |
| Liens clients expirants et révocables | Absents |
| Signatures graphiques, PDF finaux et empreintes | Absents ; actes simulés |
| Journal de preuve protégé | Absent ; historique local modifiable |
| Courriels Graph, rappels et file de reprise | Absents |
| Archivage SharePoint et reprise sur incident | Absents |
| Base transactionnelle et stockage sécurisé | Absents |
| Sauvegardes des dossiers et restauration | À concevoir pour la vraie application |

## Références

- [Construction d'une image avec Docker Compose](https://docs.docker.com/reference/compose-file/build/)
- [Docker : accès de l'hôte aux bridges](https://docs.docker.com/engine/network/drivers/bridge/)
- [Traefik : routage Docker](https://doc.traefik.io/traefik/reference/dynamic-configuration/docker/)
- [Clonage GitHub par HTTPS et dépôts privés](https://docs.github.com/en/get-started/git-basics/about-remote-repositories)
- [Docker Manager Hostinger](https://www.hostinger.com/support/12040789-hostinger-docker-manager-for-vps-simplify-your-container-deployments/)