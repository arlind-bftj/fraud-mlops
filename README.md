# Fraud MLOps

Projet de groupe : apprentissage continu pour détecter les paiements frauduleux.
Nous comparerons un modèle fixe, un réentraînement périodique et un
réentraînement déclenché par dérive, avec le même budget quotidien d'alertes.

## État du projet

Squelette initial : paquet Python installable, contrat des labels différés,
tests et CI. Les datasets, l'entraînement, DVC et le déploiement restent à
implémenter. Aucune performance de détection n'a encore été mesurée.

## Installation

Prérequis : Git et Python 3.14. Depuis la racine du dépôt :

```bash
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-freeze.txt
python -m pip install --no-build-isolation --no-deps -e .
python -m unittest discover -s tests -v
```

Sur Windows, activer avec `.venv\Scripts\Activate.ps1` dans PowerShell.
Sur Debian/Ubuntu, si la création échoue avec `ensurepip is not available`,
installer le paquet système `python3.14-venv`, puis recréer l'environnement.
Les dépendances actuelles couvrent seulement le squelette. Les dépendances ML
seront ajoutées avec la première pipeline.

## Documents

* [Architecture et diagrammes](docs/architecture.md)
* [Objectifs SMART à affiner](docs/objectifs-smart.md)
* [État de l'art et sources](docs/sources.md)
* [Fiche pratique](docs/fiche-pratique.md)
* [Protocole à valider](docs/protocole.md)
* [Premières tâches et réglages GitHub](docs/demarrage-equipe.md)
* [Contribuer](CONTRIBUTING.md)

## Organisation

`src/fraud_detection` contient le code partagé, `tests` les vérifications,
`notebooks` l'exploration et `docs` les décisions. `params.yaml` rassemble les
hypothèses initiales. Les valeurs `null` doivent être choisies avant l'expérience.

Git conserve le code et les métadonnées. DVC et un stockage GCS dédié au groupe
conserveront les données et modèles. Les documents décrivent une architecture
cible, pas des services déjà disponibles.

## Équipe

Les quatre membres complètent leurs noms et identifiants GitHub dans la première
PR de documentation. Répartir un responsable et un relecteur par tâche.
