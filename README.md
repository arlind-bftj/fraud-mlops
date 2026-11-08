# Fraud MLOps

On compare trois façons de maintenir un détecteur de fraude. On garde le modèle initial, on le réentraine régulièrement ou on le réentraine après un changement dans les données.

Pour le moment on a le squelette, quelques tests et la CI GitHub. On n’a pas encore de modèle entrainé ni de résultat.

## Démarrer

On utilise Python 3.14. Depuis le dossier du projet :

```bash
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-freeze.txt
python -m pip install --no-build-isolation --no-deps -e .
python -m unittest discover -s tests -v
```

Sur Windows, on active avec `.venv\Scripts\Activate.ps1`. Sur Ubuntu, si `ensurepip` manque, il faut installer `python3.14-venv` puis recréer l’environnement.

## Où regarder

1. [Le fonctionnement prévu](docs/architecture.md)
2. [Les données et les mesures](docs/fiche-pratique.md)
3. [Les règles de notre expérience](docs/protocole.md)
4. [Les objectifs SMART](docs/objectifs-smart.md)
5. [Les articles utiles](docs/sources.md)
6. [Les tâches à répartir](docs/demarrage-equipe.md)
7. [Comment contribuer](CONTRIBUTING.md)

On met le code dans `src/fraud_detection`, les tests dans `tests` et les essais dans `notebooks`. Les paramètres à choisir sont dans `params.yaml`. Les valeurs `null` restent à compléter avant les expériences.

Les données et modèles seront partagés avec DVC et GCS. On ajoute nos quatre noms et comptes GitHub quand on valide la première PR.
