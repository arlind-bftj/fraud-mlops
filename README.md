# Fraude bancaire et réentraînement du modèle

Peut-on détecter presque autant de fraudes qu'en réentraînant un modèle chaque semaine, tout en le réentraînant au moins deux fois moins souvent ? Ce projet répond à cette question sur des paiements bancaires simulés en comparant trois façons de mettre à jour un modèle de détection dans le temps. La réponse obtenue est oui : sur dix semaines de test, notre stratégie sur alerte conserve 99,8 % du rappel de la stratégie hebdomadaire avec 0 réentraînement au lieu de 10.

## Le problème en termes simples

Chaque jour, des milliers de paiements par carte sont enregistrés et seuls quelques-uns sont frauduleux. Notre modèle attribue un score de risque à chaque paiement : plus le score est élevé, plus l'achat paraît suspect. À la fin de la journée, on garde les 100 paiements les plus suspects. Ces 100 alertes représentent le volume qu'une équipe d'analystes peut verifier en une journée, et on mesure l'efficacité du système par le rappel (Recall@100), c'est-à-dire la part des vraies fraudes retrouvées dans ces 100 alertes quotidiennes.

On utilise les paiements simulés du *Fraud Detection Handbook*, où chaque ligne correspond à un achat avec sa date, son montant, le client et le terminal de paiement. Le simulateur introduit trois types de fraude, liés à un montant élevé, à un terminal compromis ou à une carte compromise. [Dataset utilisé](https://github.com/Fraud-Detection-Handbook/simulated-data-raw/tree/6e67dbd0a3bfe0d7ec33abc4bce5f37cd4ff0d6a)

Le jeu de données fournit aussi la réponse « fraude » ou « paiement normal ». Pour se rapprocher d'une situation réelle, on considère que cette confirmation n'arrive que sept jours plus tard. Pour un achat du 1er juillet, on connaît immédiatement le montant et l'historique passé du client, mais on attend le 8 juillet pour savoir s'il s'agissait d'une fraude et pour intégrer cette information dans l'historique du terminal ou dans un nouvel entraînement.

## Les résultats finaux en un coup d'œil

Le projet s'appuie sur trois objectifs mesurables (SMART), tous atteints : construire un modèle de départ reproductible, le déployer derrière une API dans le cloud, puis comparer nos trois stratégies de réentraînement sur dix semaines encore jamais vues.

| Objectif | Cible fixée | Résultat obtenu | Statut |
| --- | --- | --- | --- |
| 1. Baseline reproductible | Écart maximal de 0,001 sur 24 entraînements (8 variantes, 3 graines) | 912 fraudes sur 1 220 retrouvées en 14 jours (Recall@100 de 74,8 %, Precision@100 de 65,1 %), écart conforme | Atteint |
| 2. API déployée sur Cloud Run | Latence p95 < 500 ms et erreurs < 1 % sur 1 000 requêtes à 1 req/s (après 50 requêtes de chauffe) | Latence p95 de 259,60 ms, taux d'erreurs de 0,10 % (1 timeout sur 1 000), démarrage à froid à 377,24 ms | Atteint |
| 3. Comparaison des 3 stratégies | Stratégie sur alerte à au moins 95 % du rappel hebdomadaire avec au moins 50 % de réentraînements en moins | Rappel de 74,78 % contre 74,96 % (99,8 % de l'hebdomadaire) avec 0 candidat entraîné contre 10 | Atteint |

Sur les 10 semaines de comparaison finale (670 832 paiements, 5 927 fraudes et 7 000 alertes par stratégie), les modèles fixe et sur alerte détectent tous les deux 4 432 fraudes (74,78 % de rappel), contre 4 443 fraudes (74,96 % de rappel) pour la stratégie hebdomadaire.

![Évolution hebdomadaire du Recall@100](results/final-results/weekly_recall.png)

Sur ce graphique, on voit que le rappel reste globalement stable autour de 75 % d'une semaine à l'autre et que les courbes des trois stratégies sont presque superposées. Comme le rappel sur sept jours confirmés ne passe jamais plus de 5 points sous la référence de validation (75,94 %), la stratégie sur alerte ne déclenche aucun réentraînement et garde le modèle initial tout au long de l'expérience. De son côté, la stratégie hebdomadaire entraîne 10 modèles candidats (dont 6 sont refusés à la validation) en 5 minutes 43 secondes pour seulement 11 fraudes détectées en plus sur l'ensemble de la période.

## Les trois stratégies et le calendrier 2018

Les trois stratégies partent de la même forêt aléatoire initiale, reçoivent exactement les mêmes paiements dans le même ordre et émettent 100 alertes par jour. Les historiques du client et du terminal continuent d'être mis à jour dans les trois cas.

| Stratégie | Quand entraîne-t-on un nouveau modèle ? |
| --- | --- |
| Fixe | Une seule fois au départ. On conserve cette version pendant toute l'expérience. |
| Hebdomadaire | Tous les sept jours, à partir des paiements dont la confirmation est déjà arrivée. |
| Sur alerte | Quand le rappel sur les sept derniers jours confirmés baisse de plus de 5 points sous la référence de validation (75,94 %, donc sous 70,94 %), avec un délai d'attente de sept jours confirmés après chaque tentative. |

Pour les deux stratégies qui réentraînent, chaque modèle candidat est comparé au modèle en service sur les sept derniers jours confirmés, gardés à part de l'entraînement. On remplace le modèle actif uniquement si le candidat retrouve au moins autant de fraudes avec le même budget de 100 alertes par jour. La règle d'alerte et l'ensemble du protocole sont figés avant d'ouvrir les dix semaines finales.

On suit le calendrier de 2018 en laissant des intervalles tampons pour mettre à jour les historiques et laisser arriver les confirmations à J+7.

| Période | Utilisation |
| --- | --- |
| 1 au 30 avril | Constituer les premiers historiques des clients et des terminaux. |
| 1 au 28 mai | Entraîner les modèles de départ. |
| 5 au 11 juin | Comparer les variantes, choisir le modèle initial et calculer son rappel de référence (75,94 %). |
| 19 juin au 2 juillet | Analyser les erreurs de la première version. |
| 3 au 16 juillet | Évaluer la baseline (912 fraudes retrouvées sur 1 220) et vérifier le code de rejeu sur 14 jours connus. |
| 17 juillet au 24 septembre | Rejouer 10 semaines inédites pour comparer les trois stratégies. |
| Jusqu'au 1er octobre | Recevoir les dernières confirmations et calculer les résultats finaux. |

« Rejouer » signifie avancer jour par jour dans les données comme si les paiements arrivaient en temps réel. On retient 10 semaines complètes encore jamais utilisées après la période de test initiale afin d'éviter toute fuite de données.

## Architecture et navigation

La chaîne complète relie la préparation des données, le suivi des versions, la mise en service et le rejeu final. DVC orchestre la préparation, l'entraînement et l'évaluation de la baseline, tandis que GitHub Actions lance les tests et sauvegarde les fichiers sur Google Cloud Storage. Le modèle évalué est emballé avec BentoML et Docker puis déployé sur Cloud Run pour exposer un endpoint `POST /score`, et les trois stratégies de réentraînement sont comparées sur CPU via le module de rejeu.

Les détails du projet sont répartis dans le dossier `docs/` :

- [Architecture du système](docs/architecture.md) : schéma complet du flux de données, de l'entraînement au déploiement et au rejeu.
- [Objectifs SMART](docs/objectifs-smart.md) : définition chiffrée des trois objectifs et synthèse de leurs verdicts.
- [Déploiement Cloud Run](docs/deploiement-cloud-run.md) : informations du service déployé, vérification du score de référence, procédure de retour arrière et résultats du benchmark sur 1 000 requêtes.
- [Règle d'alerte de réentraînement](docs/regle-alerte-reentrainement.md) : détail du seuil de 5 points, des cas limites et du délai d'attente entre deux tentatives.
- [Protocole du rejeu final](docs/protocole-rejeu-final.md) : paramètres figés avant l'ouverture des 10 semaines et commandes d'exécution.
- [Résultats finaux](docs/resultats-finaux.md) : tableau complet des métriques par stratégie et procédure pour recalculer le bilan depuis les artefacts.
- [Sources et références](docs/sources.md) : articles scientifiques et ressources techniques utilisés pour concevoir la méthode.

## Reproduire en local (sans accès Google Cloud)

Le code du projet est disponible sur [https://github.com/arlind-bftj/fraud-mlops](https://github.com/arlind-bftj/fraud-mlops) et le protocole final figé correspond au tag `final-replay-v1`.

### Installation avec Python 3.14

Le fichier `pyproject.toml` impose Python 3.14 (`>=3.14,<3.15`) afin de garantir les mêmes versions de bibliothèques que dans `requirements-freeze.txt`. Depuis la racine du dépôt, on crée l'environnement virtuel une seule fois.

```bash
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-freeze.txt
python -m pip install --no-build-isolation --no-deps -e .
```

Sous Windows, on active l'environnement avec `.venv\Scripts\Activate.ps1` dans PowerShell. Si Python 3.14 n'est pas installé sur la machine (par exemple un poste en Python 3.11, 3.12 ou 3.13), le `Dockerfile` du dépôt sert uniquement à empaqueter l'API Cloud Run avec `models/baseline.joblib`, mais on peut exécuter la suite de tests directement via l'image officielle `python:3.14-slim` :

```bash
docker run --rm -v "$PWD:/app" -w /app python:3.14-slim sh -c \
  "pip install -q -r requirements-freeze.txt && pip install -q --no-build-isolation --no-deps -e . && python -m unittest discover -s tests -v"
```

### Tests, baseline et rejeu 100 % sans identifiants GCP

À chaque nouvelle session, on réactive l'environnement virtuel, puis on peut lancer les 139 tests unitaires et d'intégration ainsi que la pipeline complète de baseline sans aucun accès Google Cloud (`dvc repro` n'interroge pas le bucket GCS distant) :

```bash
python -m unittest discover -s tests -v
dvc repro
```

Sur un clone vierge avant `dvc repro`, la suite passe sans accès GCP (139 tests exécutés, dont 7 tests liés à l'artefact archivé ignorés automatiquement). Le premier lancement complet de `dvc repro` télécharge directement les 107 jours de la baseline (1er avril au 16 juillet 2018) depuis le dépôt public GitHub du *Fraud Detection Handbook*, prépare les variables, entraîne les 24 variantes et évalue la forêt retenue (912 fraudes détectées sur 1 220, Recall@100 de 74,75 %). Comme `models/baseline.joblib` enregistre aussi les durées d'entraînement locales (`training_seconds`), un modèle réentraîné localement produit les mêmes scores mais une empreinte SHA-256 différente de celle archivée sur GCS (`cd962613...`). Pour vérifier la parité du rejeu jour par jour en local sans GCS après `dvc repro`, on utilise donc :

```bash
python -m fraud_detection.verify_replay
```

La commande `python -m fraud_detection.final_replay` (tag `final-replay-v1`) vérifie quant à elle l'empreinte SHA-256 exacte du modèle archivé (`cd962613...`, récupéré via `dvc pull` avec accès GCS).

### Optionnel : récupérer les artefacts archivés sur Google Cloud Storage

Pour récupérer directement les données et modèles déjà produits sur un poste autorisé, on copie `.env.example` vers `.env`, puis on charge les variables avec `source .env`. On s'authentifie ensuite avec `gcloud auth application-default login`, on définit le projet de quota via `gcloud auth application-default set-quota-project "$GCP_PROJECT_ID"`, et on lance `dvc pull`.

Pour recalculer le tableau comparatif final des trois stratégies à partir des artefacts archivés sans relancer tous les entraînements, la marche à suivre exacte est détaillée dans [la section dédiée de `docs/resultats-finaux.md`](docs/resultats-finaux.md#reproduire-le-tableau-depuis-les-artefacts).
