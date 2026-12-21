# EISL Signature

Une seule application a l'adresse **https://signature-test.apps-ceimtl.cloud/**. Pour publier une nouvelle version, mettre a jour les fichiers sur GitHub puis reconstruire/recreer le service Docker existant.

Le nom technique historique du projet Docker reste `eisl-signature-demo` et le service reste `eisl-signature-web`. C'est volontaire : Compose remplace le conteneur deja en place au lieu de creer une deuxieme application. L'image se nomme `eisl-signature:local`. Le reseau et les identifiants de routage EISL existants sont conserves ; CEI et Traefik ne sont pas redeployes.

## Mettre a jour depuis GitHub

Le dossier a publier est **eisl-signature-github**, avec ce Dockerfile et ce docker-compose.yml a sa racine. Il remplace le contenu du dossier du meme nom deja present dans le depot `ceimtlca/eisl-signature`. Ne pas ajouter de dossier de version supplementaire au chemin GitHub.

Apres le commit sur `main`, dans le terminal Hostinger :

```bash
(
  set -e
  cd /opt/eisl-signature-demo
  git pull --ff-only origin main
  cd eisl-signature-github
  docker compose -p eisl-signature-demo -f docker-compose.yml config --quiet
  docker compose -p eisl-signature-demo -f docker-compose.yml up -d --build --no-deps --pull never --wait --wait-timeout 90 eisl-signature-web
)
```

Cette procedure sert pour la premiere mise a jour comme pour les suivantes. Il n'y a pas de script de bascule entre deux applications. Une courte interruption du seul site EISL est possible pendant la recreation du conteneur. En cas d'echec, lire les journaux du service : aucun retour automatique n'est annonce avec cette procedure standard Compose.

```bash
docker compose -p eisl-signature-demo -f docker-compose.yml ps
docker compose -p eisl-signature-demo -f docker-compose.yml logs --tail=80 eisl-signature-web
```

La premiere mise a jour cree le volume **eisl-signature_data** pour SQLite, les PDF et `secret.key`. Les anciens brouillons du navigateur ne sont pas importes automatiquement. Les mises a jour suivantes reutilisent ce volume : ne pas utiliser `down -v` ni un nettoyage Docker global.

## Mode actuel sans Microsoft

- `AUTH_MODE=pilot` : boutons de profils sans mot de passe ni controle d'identite. Les comptes, l'administration et les dossiers sont partages. **Documents fictifs uniquement.**
- `GRAPH_ENABLED=0` : courriels et archivage Microsoft simules. Les liens signataires sont recuperables dans les dossiers pour tester les signatures et les PDF finaux.
- Preparation PDF, modeles, signatures tapees/dessinees/importees, traces, suivi et exports sont conserves.
- Limites du pilote : 30 dossiers, 250 Mio de fichiers et 20 Mio d'etat applicatif par defaut, reglables dans `.env` ; aucune suppression automatique.

Aucun `.env` n'est necessaire pour commencer : les valeurs par defaut suffisent. Pour changer les reglages, copier `.env.example` en `.env` sur la VM, puis le proteger avec `chmod 600 .env`. Ne pas publier ce fichier. Le demarrage detecte le gateway Docker de confiance ; `FORWARDED_ALLOW_IPS` peut rester vide.

## Microsoft 365 et sauvegardes

Le [guide Microsoft 365](docs/MICROSOFT_365.md) explique l'activation d'Entra puis de Graph, la conservation des dossiers et la revocation des anciens acces pilotes. Les integrations restent independantes : le SSO peut fonctionner avec les courriels simules. Les anciennes simulations ne sont pas expediees automatiquement a l'activation de Graph.

Apres la premiere mise a jour, une sauvegarde coherente du seul service EISL peut etre lancee avec :

```bash
bash scripts/sauvegarder.sh
```

Elle interrompt brievement EISL et conserve les archives locales sous `/opt/eisl-signature-backups`. Ces archives contiennent la cle et les documents : les chiffrer avant toute copie hors serveur, et tester leur restauration dans un volume distinct. Sauvegarder egalement `.env` et conserver les revisions Git/images connues fonctionnelles avant les mises a jour.

Cette application reste un pilote sans certification de signature numerique. Les gros PDF ne peuvent pas encore etre remis par Graph au-dela de 2,2 Mo de pieces jointes par courriel. Une recette Microsoft, confidentialite, sauvegarde/restauration et mobile reste requise avant usage client. La licence du moteur PyMuPDF doit etre validee pour l'usage de l'organisation.

Voir [VALIDATION.md](VALIDATION.md) et [tests/README.md](tests/README.md).
