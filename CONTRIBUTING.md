# Travailler ensemble

On crée une branche par tâche puis une PR vers `main`. Un autre membre relit avant la fusion. On garde le code simple avec des fonctions courtes et des commentaires seulement quand ils aident à comprendre.

```bash
git switch main
git pull --ff-only
git switch -c feat/ma-tache
# Après les changements
python -m unittest discover -s tests -v
git add chemin/du/fichier
git commit -m "Describe the change"
git push -u origin feat/ma-tache
```

On utilise Python 3.14. On ajoute les dépendances dans `pyproject.toml` et leurs versions validées dans `requirements-freeze.txt`.

On documente les changements de méthode dans `docs/protocole.md`. On garde les secrets hors du dépôt et les datasets complets dans DVC. Chaque résultat doit préciser les données, la période et le modèle utilisé.
