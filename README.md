# Fraud MLOps

On cherche à savoir si réentrainer après un changement permet de garder une bonne détection avec moins d’entraînements. On comparera un modèle fixe, un réentraînement hebdomadaire et un réentraînement déclenché par dérive.

Notre première baseline fonctionne en local. Elle compare une régression logistique et une forêt aléatoire. Le réentraînement automatique et le cloud viendront ensuite.

## Relancer

On utilise Python 3.14 depuis la racine du dépôt.

```bash
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-freeze.txt
python -m pip install --no-build-isolation --no-deps -e .
python -m fraud_detection.prepare
python -m fraud_detection.baseline
python -m unittest discover -s tests -v
```

Sur Windows on active avec `.venv\Scripts\Activate.ps1`. Sur Ubuntu il faut `python3.14-venv` si la création de l’environnement échoue.

Le premier lancement télécharge 93 jours du [dataset simulé officiel](https://github.com/Fraud-Detection-Handbook/simulated-data-raw/tree/6e67dbd0a3bfe0d7ec33abc4bce5f37cd4ff0d6a). Les suivants réutilisent les fichiers locaux. On ne télécharge aucun fichier pickle venant d’une autre source.

## Notre méthode

On fixe 100 transactions à examiner par jour avant le test. On garde le montant, le paiement de nuit ou le weekend et le nombre et montant moyen des paiements précédents du client sur 1, 7 et 30 jours. Aucun identifiant, label ou scénario de fraude ne sert de variable au modèle.

| Période de 2018 incluse | Utilisation | Transactions | Fraudes |
| --- | --- | --- | --- |
| 1 au 30 avril | Historique des clients | | |
| 1 au 28 mai | Entraînement | 268 692 | 2 397 |
| 5 au 11 juin | Choix du modèle | 67 042 | 557 |
| 19 juin au 2 juillet | Test final | 134 354 | 1 241 |

On laisse sept jours entre entraînement, validation et test pour attendre les labels. Les paiements de ces intervalles servent seulement aux historiques. La normalisation apprend sur l’entraînement. Les historiques excluent le paiement actuel et ceux à la même heure exacte.

On choisit le meilleur Recall@100 sur la validation, puis AP en cas d’égalité. On garde ce modèle sans le réentrainer pour le test. Les dates de fin dans `params.yaml` sont exclues. Si on change un paramètre, on relance les deux commandes.

## Premiers résultats

| Période | Modèle | Recall@100 | Precision@100 | AP |
| --- | --- | --- | --- | --- |
| Validation | Régression logistique | 26,4 % | 21,0 % | 0,215 |
| Validation | Forêt aléatoire | 30,0 % | 23,9 % | 0,300 |
| Test | Forêt retenue | 32,2 % | 28,6 % | 0,328 |
| Test | Tirage aléatoire avec graine 42 | 1,2 % | 1,1 % | 0,010 |

On retrouve 400 fraudes sur 1 241 avec 1 400 alertes sur le test. Le tirage aléatoire en retrouve 15. C’est un premier repère utile, mais pas encore une preuve que notre continuous learning apporte un gain.

Recall@100 mesure la part des fraudes retrouvées. Precision@100 mesure la part de vraies fraudes dans nos alertes. On additionne les journées avant de calculer ces deux mesures. AP résume le classement sur toute la période. Un jour sans fraude a un rappel non défini.

![Rappel quotidien sur le test](results/baseline/recall.png)

Les chiffres sont limités à une période simulée et une graine. Notre mesure porte sur les transactions, pas les cartes du Handbook. Le tableau IEEE-CIS partagé par le groupe utilise un autre dataset et ne donne pas une cible comparable. Les 80 % du SMART restent donc à revoir.

## Où regarder

1. `src/fraud_detection/prepare.py` télécharge les données et prépare les variables et les périodes
2. `src/fraud_detection/baseline.py` entraîne, choisit, teste et sauvegarde le modèle
3. `src/fraud_detection/metrics.py` calcule les mesures
4. `results/baseline` contient les résultats, le graphique et les versions utilisées

Le modèle est dans `models/baseline.joblib` et les prédictions dans `reports/predictions.csv.gz`. Ces fichiers et les données restent hors de Git et se recréent avec les commandes. DVC et GCS restent à ajouter.

Les tests GitHub tournent à chaque push. Le lancement manuel de la CI exécute aussi la baseline et conserve le modèle et les résultats pendant sept jours. Le bouton manuel sera disponible après fusion du workflow dans `main`. Aucun service Google Cloud n’est créé.

On travaille sur une branche par tâche et on fait relire la PR avant fusion. Les dépendances sont dans `pyproject.toml` et les versions exactes dans `requirements-freeze.txt`.

Pour la suite on garde seulement [le SMART](docs/objectifs-smart.md), [le schéma prévu](docs/architecture.md) et [les sources](docs/sources.md).
