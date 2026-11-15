# Fraud MLOps

On cherche à savoir si réentrainer après un changement permet de garder une bonne détection avec moins d’entraînements. On comparera un modèle fixe, un réentraînement hebdomadaire et un réentraînement déclenché par dérive.

Notre baseline compare une régression logistique et une forêt aléatoire. DVC relie les étapes et conserve les versions des données et du modèle. On reste sur des expériences lancées manuellement.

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

Sur Windows on active avec `.venv\Scripts\Activate.ps1`. Sur Ubuntu il faut `python3.14-venv` si la création de l’environnement échoue.

Le premier lancement télécharge 93 jours du [dataset simulé officiel](https://github.com/Fraud-Detection-Handbook/simulated-data-raw/tree/6e67dbd0a3bfe0d7ec33abc4bce5f37cd4ff0d6a). Les suivants réutilisent les fichiers locaux. On ne télécharge aucun fichier pickle venant d’une autre source.

## Notre méthode

On fixe 100 transactions à examiner par jour avant le test. On garde le montant, le paiement de nuit ou le weekend et le nombre et montant moyen des paiements précédents du client sur 1, 7 et 30 jours. Aucun identifiant, label ou scénario de fraude ne sert de variable au modèle.

| Période de 2018 incluse | Utilisation | Transactions | Fraudes |
| --- | --- | --- | --- |
| 1 au 30 avril | Historique des clients | | |
| 1 au 28 mai | Entraînement | 268 692 | 2 397 |
| 5 au 11 juin | Choix du modèle | 67 042 | 557 |
| 19 juin au 2 juillet | Test de la baseline | 134 354 | 1 241 |

On laisse sept jours entre entraînement, validation et test pour attendre les labels. Les paiements de ces intervalles servent seulement aux historiques. La normalisation apprend sur l’entraînement. Les historiques excluent le paiement actuel et ceux à la même heure exacte.

On choisit le meilleur Recall@100 sur la validation, puis AP en cas d’égalité. On garde ce modèle sans le réentrainer pour le test. Les dates de fin dans `params.yaml` sont exclues. Si on change un paramètre, on relance `dvc repro`.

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

## Pourquoi on manque des fraudes

| Scénario du simulateur | Détectées | Manquées |
| --- | --- | --- |
| Montant élevé | 102 sur 102 | 0 |
| Terminal compromis | 3 sur 781 | 778 |
| Client compromis | 295 sur 358 | 63 |

Les terminaux compromis représentent 92,5 % des fraudes manquées. Pour 637 de ces 778 paiements, une fraude antérieure sur le terminal était déjà confirmée avec notre délai de sept jours. Notre modèle ne reçoit pourtant aucune information sur le terminal. On a aussi 1 000 fausses alertes sur 1 400.

On relance ce diagnostic avec `python -m fraud_detection.diagnose` après la baseline. Le [graphique](results/diagnosis/errors.png) et les [chiffres](results/diagnosis/summary.json) sont conservés. Le scénario est l’étiquette finale du simulateur et sert uniquement à expliquer les erreurs, jamais à entraîner. Ce signal compte toute fraude confirmée depuis avril, même ancienne ou liée à un autre scénario. Il ne garantit pas de retrouver ces paiements et un terminal déjà signalé peut aussi recevoir des paiements légitimes.

La prochaine piste est le nombre de paiements et la proportion de fraudes confirmées par terminal sur 7 et 30 jours. On respecte le délai des labels. On compare sur la validation avec la même forêt et les mêmes 100 alertes, sans changer plusieurs choses à la fois. Cette piste reprend les [variables du Handbook](https://fraud-detection-handbook.github.io/fraud-detection-handbook/Chapter_3_GettingStarted/BaselineFeatureTransformation.html).

Le test actuel devient une période de diagnostic. On garde une période future encore inutilisée pour évaluer les améliorations. Ensuite on fixe les mêmes variables et le même algorithme pour les trois stratégies. Cela permet de mesurer l’effet du réentraînement sans le confondre avec l’ajout de variables. On garde notre première baseline comme référence, sans chercher à la rendre faible.

## Modifier et conserver une expérience

On change le code ou `params.yaml`, puis on lance `dvc repro`. DVC refait les étapes concernées. Sans changement il réutilise les fichiers déjà calculés. `dvc repro --force` force une nouvelle exécution.

On compare avec `dvc params diff` et `dvc metrics diff`. Chaque expérience retenue a son commit Git avec `dvc.lock`, les paramètres et les petits résultats. Les données, le modèle et les prédictions restent dans le cache DVC puis dans le bucket après `dvc push`. Le test actuel sert au diagnostic, pas au choix des réglages.

Pour retrouver une expérience on revient à son commit puis on lance `dvc pull`. Cela fonctionne pour les versions enregistrées avec DVC et envoyées au bucket. Le cache local seul ne suffit pas pour partager avec le groupe.

## Connecter le stockage du labo

Le stockage fonctionne dans `gs://mlops-baftiju-bucket/fraud-mlops`. On a vérifié `dvc push` puis `dvc pull` depuis une copie neuve sans cache. Le modèle et les données récupérés sont identiques. Pour connecter un autre poste avec un compte autorisé sur le bucket :

```bash
cp .env.example .env
source .env
gcloud auth application-default login
gcloud auth application-default set-quota-project "$GCP_PROJECT_ID"
dvc remote modify storage url "$DVC_REMOTE_URL"
dvc push
```

On ne met aucun identifiant Google dans Git. On réutilise le bucket existant sans créer de machine cloud. Le stockage et les transferts consomment une partie du crédit du labo.

## Où regarder

1. `dvc.yaml` relie téléchargement, préparation, entraînement, évaluation et diagnostic
2. `src/fraud_detection/train.py` contient les deux modèles et le choix sur validation
3. `src/fraud_detection/evaluate.py` mesure le modèle sauvegardé
4. `results` contient les chiffres, les graphiques et les versions utilisées

Les tests GitHub tournent à chaque push. Sur `main`, la CI fait `dvc pull`, `dvc repro` puis `dvc push`. On peut aussi la lancer depuis Actions, CI, Run workflow en choisissant `main`. DVC réutilise les résultats si rien n’a changé.

Google fournit des identifiants temporaires à cette pipeline sans clé à copier dans GitHub. Elle peut lire et ajouter des fichiers uniquement dans le dossier `fraud-mlops`, sans les supprimer. Les autres branches et les PR exécutent seulement les tests.

Le modèle et les résultats sont téléchargeables dans l’artefact GitHub pendant sept jours. Le bucket conserve aussi les paramètres, les métriques et `dvc.lock` dans `fraud-mlops/runs`, avec le numéro de l’exécution et du commit. Pour restaurer une exécution de CI on reprend ce commit et ces fichiers avant `dvc pull`. On fait relire les changements avant fusion.

Pour la suite on garde [le SMART](docs/objectifs-smart.md), [le schéma prévu](docs/architecture.md) et [les sources](docs/sources.md).
