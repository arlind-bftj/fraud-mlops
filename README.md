# Fraude bancaire et réentraînement du modèle

Peut-on détecter presque autant de fraudes qu’en réentraînant un modèle chaque semaine, tout en le réentraînant deux fois moins souvent ? C’est la question de notre projet.

On donne un score à chaque paiement. Plus il est élevé, plus le paiement semble suspect. À la fin de chaque journée, on garde les 100 paiements les plus suspects. Ces 100 alertes représentent le travail qu’une équipe pourrait vérifier dans la journée.

## Les données et les confirmations

On utilise les paiements simulés du *Fraud Detection Handbook*. Une ligne correspond à un achat. On connaît sa date, son montant, le client et le terminal de paiement. Le simulateur ajoute trois types de fraude, liés à un montant élevé, à un terminal compromis ou à une carte compromise. [Dataset utilisé](https://github.com/Fraud-Detection-Handbook/simulated-data-raw/tree/6e67dbd0a3bfe0d7ec33abc4bce5f37cd4ff0d6a)

Le jeu de données donne aussi la réponse « fraude » ou « paiement normal ». Pour se rapprocher d’une situation réelle, on suppose qu’elle arrive sept jours plus tard. Pour un achat du 1er juillet, on connaît immédiatement le montant. On attend le 8 juillet pour savoir si cet achat était une fraude et pour utiliser sa confirmation dans l’historique du terminal.

## Les trois stratégies

On part de la même forêt aléatoire, le modèle de départ retenu pour le séminaire. On lui présente les mêmes paiements dans le même ordre et on garde 100 alertes par jour. Les historiques du client et du terminal évoluent dans les trois cas.

| Stratégie | Quand entraîne-t-on un nouveau modèle ? |
| --- | --- |
| Fixe | Une seule fois au départ. On garde cette version pour toute l’expérience. |
| Hebdomadaire | Tous les sept jours, avec les paiements dont on connaît déjà la réponse. |
| Sur alerte | Quand la part des fraudes retrouvées baisse. On testera d’abord une baisse de plus de 5 points sur sept jours confirmés par rapport au rappel de validation. |

Pour les deux stratégies qui réentraînent, on compare le nouveau modèle au modèle en service sur sept jours confirmés, gardés à part de l’entraînement. On adopte le nouveau s’il retrouve au moins autant de fraudes avec le même nombre d’alertes. On fixera la règle d’alerte avant la comparaison finale.

## Comment on découpe les données

On suit le calendrier de 2018. Les périodes entre les étapes servent à mettre à jour les historiques et à laisser arriver les confirmations.

| Période | Utilisation |
| --- | --- |
| 1 au 30 avril | Constituer les premiers historiques. |
| 1 au 28 mai | Entraîner les modèles de départ. |
| 5 au 11 juin | Comparer les variantes et choisir le modèle. |
| 19 juin au 2 juillet | Comprendre les erreurs de la première version. |
| 3 au 16 juillet | Comparer les deux versions présentées au séminaire. On réutilisera ces 14 jours connus pour vérifier le code de rejeu. |
| 17 juillet au 24 septembre | Rejouer 10 semaines inédites pour comparer les trois stratégies. |
| Jusqu’au 1er octobre | Recevoir les dernières confirmations et calculer les résultats. |

« Rejouer » signifie avancer jour par jour dans les données comme si les paiements arrivaient aujourd’hui. Le séminaire annonçait 12 semaines. On en a retenu 10 pour garder des semaines complètes encore jamais utilisées après le test du séminaire.

## Ce qui fonctionne et ce qu’il reste à faire

Sur les 14 jours du séminaire, la première forêt avait retrouvé 425 fraudes. En ajoutant l’historique des terminaux et le rapport entre le montant d’un achat et les habitudes du client, on en retrouve 912 sur 1 220. C’est un rappel de 74,8 % (Recall@100). Parmi nos 1 400 alertes, 912 étaient de vraies fraudes, soit une précision de 65,1 % (Precision@100). [Graphique des deux modèles](results/baseline/comparison.png) · [Résultats détaillés](results/baseline/metrics.json)

Aujourd’hui, DVC enchaîne la préparation des données, l’entraînement et l’évaluation. GitHub Actions lance les tests et, sur `main`, reproduit la pipeline et sauvegarde les fichiers dans Google Cloud Storage.

La prochaine étape est de rendre le modèle accessible par une API, un service auquel on envoie les informations d’un paiement pour obtenir son score. On vérifiera ensuite les 100 alertes par jour avec le modèle fixe. Une fois le rejeu validé, on ajoutera le réentraînement hebdomadaire puis le réentraînement sur alerte. [Schéma de l’architecture](docs/architecture.md) · [Objectifs SMART](docs/objectifs-smart.md) · [Déploiement Cloud Run](docs/deploiement-cloud-run.md) · [Sources](docs/sources.md)

## Prendre une tâche

Ouvre une tâche libre et regarde la rubrique « Prérequis ». Si les tâches liées sont terminées, clique sur « Assign yourself » pour que les autres voient qui s’en occupe. La rubrique « Terminé quand » indique ce qu’il faut montrer avant de fermer le ticket. [Tickets du groupe](https://github.com/arlind-bftj/fraud-mlops/issues) · [Mise en place du tableau](https://github.com/arlind-bftj/fraud-mlops/issues/1)

## Relancer la baseline sur son poste

Depuis la racine du dépôt, avec Python 3.14 installé, on crée l’environnement une seule fois.

```bash
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-freeze.txt
python -m pip install --no-build-isolation --no-deps -e .
```

Sous Windows, on active l’environnement avec `.venv\Scripts\Activate.ps1` dans PowerShell. À chaque nouvelle session, on réactive l’environnement, puis on peut lancer les tests et la baseline.

```bash
python -m unittest discover -s tests -v
dvc repro
```

Le premier lancement complet télécharge les 107 jours utilisés au séminaire. Pour changer un réglage et refaire l’expérience, on modifie `params.yaml`, puis on relance `dvc repro`. Les modèles sont enregistrés dans `models` et les résultats dans `results`.

Pour récupérer la version déjà entraînée sur un poste autorisé, on copie `.env.example` vers `.env`, puis on charge ce fichier avec `source .env`. On s’identifie avec `gcloud auth application-default login`, puis on lance `gcloud auth application-default set-quota-project "$GCP_PROJECT_ID"` et `dvc pull`.
