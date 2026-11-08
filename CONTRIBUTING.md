# Contribuer

Une tâche correspond à une issue et une branche courte, par exemple
`feat/data-import`, `feat/baseline` ou `docs/protocol`.
Ouvrir une pull request vers `main` et demander la relecture d'un autre membre.
Fusionner après validation des vérifications CI et des discussions.

```bash
git switch main
git pull --ff-only
git switch -c feat/nom-de-la-tache
# Après les modifications et les vérifications
git add chemin/des/fichiers
git commit -m "Describe the change"
git push -u origin feat/nom-de-la-tache
```

Utiliser Python 3.14 et un environnement virtuel personnel. Après installation :

```bash
python -m compileall -q src tests
python -m unittest discover -s tests -v
```

Les changements de protocole sont documentés dans `docs/protocole.md`.
Les résultats d'expériences indiquent la graine, les périodes et les versions.
Calculer les historiques uniquement avec le passé. Respecter la disponibilité
des labels. Ne jamais ajouter des secrets, données complètes ou modèles à Git.

Déclarer les dépendances directes dans `pyproject.toml`, puis verrouiller les
versions dans `requirements-freeze.txt` depuis un environnement propre validé
par le groupe. Les versions installées et la CI doivent rester cohérentes.
