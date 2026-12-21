# Validation EISL Signature

Le projet est prepare pour mettre a jour la seule application EISL Signature deja deployee. Aucune commande n'a ete executee sur la VM par l'assistant pendant cette preparation.

Controles applicatifs :

- `tests/test_workflow.py` : PDF, signatures, droits, modeles, exceptions, exports, expiration et revocation.
- `tests/test_modes.py` : pilote sans Microsoft, liens/envois simules, cookies HTTPS, quota de dossiers, association a Entra en conservant les dossiers, revocation des sessions et reseau hors verrou de la base.
- `tests/test_deployment.py` : conservation du projet `eisl-signature-demo`, du service `eisl-signature-web`, du reseau et de la route existants ; volume applicatif stable ; absence de port public et de socket Docker ; detection du gateway proxy.
- Syntaxe Python/JavaScript/Bash et YAML Compose.

Les anciens scripts de bascule et de retour entre deux applications ont ete retires : la mise a jour utilise uniquement Docker Compose. Il n'y a pas de retour automatique promis apres une mise a jour echouee. Les sauvegardes et references Git/images permettent de preparer un retour manuel adapte aux donnees.

La construction Linux reelle, les permissions du volume et le routage final ne sont pas testes sur le PC, ou Docker n'est pas installe. Le navigateur et les integrations Microsoft reelles necessitent une recette sur l'environnement cible. Les dependances epinglees passent les tests locaux ; ce n'est pas un audit de vulnerabilites ou de conformite.

Le mode pilote est partage sans authentification : documents fictifs uniquement. Aucun secret Microsoft ni fichier de donnees de test n'est publie.