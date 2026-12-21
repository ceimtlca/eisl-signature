# Tests EISL Signature

Dans un environnement Python isole, sans donnees reelles :

```bash
pip install -r requirements-dev.txt
python -B tests/test_deployment.py
python -B tests/test_modes.py
python -B tests/test_workflow.py
```

Les tests de deploiement verifient les identifiants Docker a conserver et la detection du proxy. Les tests de modes couvrent l'acces pilote, les envois simules, l'association du compte a Entra et la disponibilite de l'API pendant un appel reseau factice. Le parcours fonctionnel couvre les PDF et les droits. Aucun appel Microsoft n'est effectue.

Docker Linux, le navigateur, la vraie connexion Entra et les permissions Graph/SharePoint necessitent une recette ciblee sur la VM.