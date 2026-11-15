# Fraud MLOps

On veut comparer un modèle fixe, un réentraînement hebdomadaire et un réentraînement déclenché par dérive. On commence par une baseline solide avec une pipeline DVC, GitHub Actions et le stockage GCS.

## Relancer

On utilise Python 3.14 depuis la racine du dépôt.

```bash
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-freeze.txt
python -m pip install --no-build-isolation --no-deps -e .
dvc repro
python -m unittest discover -s tests -v
```

Sur Windows on active avec `.venv\Scripts\Activate.ps1`. Sur Ubuntu il faut `python3.14-venv` si la création échoue. Le premier lancement récupère 107 jours du [dataset officiel](https://github.com/Fraud-Detection-Handbook/simulated-data-raw/tree/6e67dbd0a3bfe0d7ec33abc4bce5f37cd4ff0d6a).

## Ce qu’on teste

On garde le montant, nuit et weekend et le nombre et montant moyen des paiements précédents du client sur 1, 7 et 30 jours. On compare quatre jeux de variables pour chacun des deux modèles.

1. Les variables initiales
2. Les ratios entre le montant actuel et les montants moyens du client
3. Le nombre de paiements et la part de fraudes confirmées par terminal sur 1 et 7 jours
4. Les ratios et l’historique du terminal ensemble

Les fenêtres du terminal portent sur les confirmations arrivées pendant le dernier jour ou les sept derniers jours. On suppose que tous les labels deviennent disponibles après sept jours. Une transaction au jour 20 peut donc utiliser les réponses jusqu’au jour 13. Cette idée vient du [Handbook](https://fraud-detection-handbook.github.io/fraud-detection-handbook/Chapter_3_GettingStarted/BaselineFeatureTransformation.html).

Le modèle reçoit ces agrégats calculés avec le passé. Les identifiants et le scénario servent à préparer ou expliquer les données. Le label actuel ne sert jamais d’entrée.

## Choix sur validation

On entraîne du 1 au 28 mai 2018 et on choisit sur le 5 au 11 juin. On attend les labels entre les périodes. La normalisation apprend uniquement sur l’entraînement.

On teste les graines 42, 43 et 44, soit 24 entraînements. On choisit le meilleur Recall@100 moyen puis AP en cas d’égalité. On conserve le modèle de graine 42 de la variante retenue pour le test.

| Modèle | Variables | Recall@100 moyen | AP moyenne |
| --- | --- | --- | --- |
| Régression logistique | Variables initiales | 26,4 % | 0,215 |
| Régression logistique | Avec ratios de montant | 30,5 % | 0,270 |
| Régression logistique | Avec historique du terminal | 65,4 % | 0,548 |
| Régression logistique | Avec terminal et ratios | 68,4 % | 0,567 |
| Forêt aléatoire | Variables initiales | 30,2 % | 0,300 |
| Forêt aléatoire | Avec ratios de montant | 30,5 % | 0,310 |
| Forêt aléatoire | Avec historique du terminal | 71,7 % | 0,549 |
| Forêt aléatoire | Avec terminal et ratios | 75,7 % | 0,624 |

Les résultats de chaque graine sont dans `results/experiments/validation.csv`. Pour la variante retenue le rappel va de 75,4 % à 75,9 % sur validation.

## Comparaison sur une nouvelle période

Le premier test du 19 juin au 2 juillet avait donné 32,2 % de rappel. Il a servi au diagnostic. On évalue maintenant les deux modèles sur les mêmes transactions du 3 au 16 juillet, choisies avant les nouveaux essais. On garde l’entraînement de mai et 100 alertes par jour.

Ce test contient 133 875 transactions et 1 220 fraudes. On émet 1 400 alertes.

| Modèle | Fraudes détectées | Recall@100 | Precision@100 | AP |
| --- | --- | --- | --- | --- |
| Forêt initiale | 425 | 34,8 % | 30,4 % | 0,352 |
| Forêt avec terminal et ratios | 912 | 74,8 % | 65,1 % | 0,667 |
| Tirage aléatoire | 12 | 1,0 % | 0,9 % | 0,009 |

On retrouve 487 fraudes supplémentaires, soit 39,9 points de rappel en plus. Les fausses alertes passent de 975 à 488. Recall@100 rapporte les fraudes trouvées à toutes les fraudes. Precision@100 rapporte les fraudes trouvées aux alertes. On additionne les journées avant de calculer ces taux. AP résume le classement sur toute la période.

![Comparaison sur le même test](results/baseline/comparison.png)

| Scénario simulé | Fraudes présentes | Forêt initiale | Modèle retenu |
| --- | --- | --- | --- |
| Montant élevé | 79 | 79 | 77 |
| Terminal compromis | 737 | 6 | 499 |
| Client compromis | 404 | 340 | 336 |

Le gain vient surtout des terminaux. Le budget fixe implique aussi quelques fraudes en moins sur les deux autres scénarios. Le modèle reste fixe pendant le test et ses variables utilisent les nouvelles confirmations disponibles. Les stratégies de réentraînement restent à construire.

Ces résultats concernent une simulation et 14 jours. Les trois graines vérifient la stabilité de l’entraînement sur validation. Elles ne remplacent pas plusieurs périodes de test. Ces 14 jours sont désormais consultés. On fixera les règles des stratégies et les périodes du rejeu final avant son lancement.

## Conserver et partager

On change le code ou `params.yaml` puis on lance `dvc repro`. `dvc repro --force` refait tout. `dvc params diff` et `dvc metrics diff` comparent les expériences. Chaque version retenue a un commit avec le verrou DVC et les petits résultats.

`dvc push` envoie les données, le modèle retenu, la référence et les prédictions dans GCS. Pour reprendre une version on revient à son commit puis on fait `dvc pull`. Les modèles sont dans `models` et les chiffres dans `results`.

Pour connecter un poste autorisé au bucket du labo :

```bash
cp .env.example .env
source .env
gcloud auth application-default login
gcloud auth application-default set-quota-project "$GCP_PROJECT_ID"
dvc push
```

Les tests GitHub tournent à chaque push. Sur `main`, la CI lance `dvc pull`, `dvc repro` puis `dvc push`. On peut aussi la lancer manuellement dans Actions. Les artefacts restent sept jours dans GitHub. Le dossier `fraud-mlops/runs` du bucket conserve le compte rendu de chaque exécution CI.

Pour la suite on garde [le SMART](docs/objectifs-smart.md), [le schéma prévu](docs/architecture.md) et [les sources](docs/sources.md).
