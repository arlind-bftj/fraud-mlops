# Architecture MLOps proposée pour la détection de fraude

Brouillon à discuter en groupe, fondé sur le TP local « A guide to MLOps ». Les diagrammes représentent une architecture proposée, pas une infrastructure déjà déployée.

## 1. Ce que nous reprenons du TP

| Partie du TP | Principe à conserver | Adaptation à la fraude |
| --- | --- | --- |
| 1. Scripts et DVC | Pipeline reproductible, paramètres, métriques et artefacts versionnés | Validation des transactions, variables historiques, découpage temporel, entraînement et évaluation |
| 2. GitHub, stockage distant et CML | Travail par branches et PR, partage des données et rapports de comparaison | Dépôt commun, remote DVC GCS, rapport Recall@K, Precision@K et AP |
| 3. BentoML, Docker et déploiement | Modèle empaqueté, image identifiable, service cloud | Modèle scikit-learn avec son prétraitement, API de scoring et image immuable |
| 4. Logs et Evidently | Référence de monitoring, données observées, rapport et décision | Dérive des montants et variables historiques, scores, erreurs et performances après confirmation des labels |
| 5. Nouveaux labels et réentraînement | Boucle de retour vers la pipeline | Révélation différée des labels du simulateur, puis constitution d’un nouvel instantané d’entraînement |

Le chapitre 4.5 du TP prévoit une revue de l’alerte avant action. Notre stratégie automatique étendra ce principe avec une règle de déclenchement et une validation du candidat. Les statistiques d’image et embeddings du TP seront remplacés par nos variables tabulaires. Leurs seuils ne sont pas transférables.

Label Studio ne sera pas nécessaire au départ, car nous disposons des labels du simulateur. Le contrôleur de rejeu les cache au modèle jusqu’à leur date de disponibilité.

## 2. Diagramme de la première itération

```mermaid
flowchart TB
    subgraph DEV["Développement et intégration"]
        G["GitHub : code, paramètres, métadonnées DVC"]
        CI["GitHub Actions : tests et rapport de PR"]
        P["DVC sur CPU : préparer, entraîner, évaluer"]
        V["Validation et choix du modèle"]
        G --> CI --> P --> V
        V --> R["Rapport CML / artefact de CI"]
    end
    S[("GCS : données et modèles versionnés par DVC")]
    S --> P
    P --> S
    V -->|"version approuvée"| B["BentoML + Docker"]
    B --> REG[("Artifact Registry : image versionnée")]
    subgraph CLOUD["Cloud : hébergement à confirmer"]
        API["API de scoring : prétraitement et modèle"]
    end
    REG -->|"déploiement CI/CD"| API
    S --> REPLAY["Rejeu chronologique et calcul des variables"]
    REPLAY -->|"transactions enrichies sans label"| API
    API -->|"scores et version"| OUT["Collecteur : prédictions et top K quotidien"]
    REPLAY -->|"labels rendus disponibles après délai"| LABELS[("Labels disponibles")]
    OUT --> LOGS[("GCS : journaux de rejeu")]
    LOGS --> MON["Monitoring : dérive, qualité et performances"]
    LABELS --> MON
    P --> REF[("Référence de monitoring versionnée")]
    REF --> MON
    MON --> REPORT["Rapports et courbes"]
```

L’entraînement est lancé localement ou par un runner CPU GitHub Actions. GCS conserve les fichiers lourds. Git conserve leurs références DVC. La CI publie les données et artefacts avant les métadonnées qui les référencent. L’API seule doit être hébergée dans le cloud pour la première démonstration.

Le rejeu et le calcul des rapports peuvent tourner localement ou dans un job de CI. Les journaux sont envoyés à GCS à la fin de chaque lot. Les logs techniques de l’API sont collectés séparément et rattachés au même identifiant de requête. Les fichiers internes au conteneur ne sont pas notre stockage durable.

## 3. Diagramme de la boucle avancée

```mermaid
flowchart LR
    PRED["Prédictions enregistrées"] --> MON["Monitoring par période simulée"]
    LAB["Labels disponibles à la date simulée"] --> MON
    MON --> POLICY{"Politique de mise à jour"}
    POLICY -->|"fixe ou aucun déclenchement"| KEEP["Conserver le modèle"]
    POLICY -->|"échéance ou alerte de dérive"| SNAP["Instantané des données admissibles"]
    LAB --> SNAP
    SNAP --> TRAIN["Pipeline DVC : modèle candidat"]
    TRAIN --> EVAL["Comparer candidat et modèle actuel"]
    CURRENT["Modèle actuellement utilisé"] --> EVAL
    VAL["Validation distincte, labels déjà connus"] --> EVAL
    EVAL --> GATE{"Critères de promotion respectés ?"}
    GATE -->|"non"| KEEP
    GATE -->|"oui"| DEPLOY["Publier puis déployer la version validée"]
    DEPLOY --> PRED
```

Une alerte ne prouve pas une perte de qualité. Elle peut déclencher un entraînement candidat. La décision de promotion utilise une validation aux labels connus, distincte de l’entraînement. Le jeu de test futur n’intervient pas dans cette décision. Les critères sont fixés sur la période de développement.

Pour comparer les trois stratégies, chaque exécution possède son propre état, son modèle et ses journaux. Les transactions et les dates de disponibilité des labels sont identiques. Une même API mise à jour par trois expériences simultanées rendrait la comparaison invalide.

Le rejeu accéléré utilise une horloge simulée. Un contrôleur Python déclenche les opérations à chaque fin de journée simulée. Un cron quotidien réel ne suffit pas à rejouer plusieurs mois en une séance. Les expériences comparatives peuvent rester locales sur CPU, avec une démonstration séparée du déploiement cloud d’une version sélectionnée.

## 4. Contrats importants avant d’écrire le code

### Calcul des variables

Pour la première version, `features.py` est partagé entre préparation et rejeu. Il calcule les historiques en respectant l’ordre du temps. L’API reçoit le montant, les variables temporelles et les agrégations déjà calculées. Elle applique le prétraitement ajusté à l’entraînement, puis le modèle.

Une requête isolée contenant seulement un montant ne permet pas de reconstituer l’historique du client. Une future API recevant uniquement des paiements bruts demanderait un stockage d’historique supplémentaire. Ce service n’est pas nécessaire au périmètre initial.

### Prédictions et labels

Une prédiction contient au minimum `run_id`, `transaction_id`, `event_time`, `prediction_time`, `model_version`, `feature_version`, `score` et `latency_ms`.

Les labels sont dans une table séparée avec `transaction_id`, `label` et `label_available_at`. La jointure avec les prédictions se fait seulement quand le label est disponible. Le label et le scénario de fraude sont absents des requêtes de prédiction.

Le score sert au classement. Nous ne le présentons pas comme une probabilité calibrée sans l’avoir vérifié. La liste top K est calculée à la fin de chaque journée simulée. Elle représente une file de vérification, pas un blocage immédiat.

### Traçabilité et retour arrière

Un manifeste de version relie commit Git, empreinte des données, paramètres, schéma des variables, modèle, référence de monitoring et image Docker. Charger le modèle par version explicite. `latest` ne suffit pas pour reproduire une expérience ou revenir en arrière.

La référence de monitoring correspond au modèle déployé. Lors d’une promotion, mettre à jour cet ensemble de façon cohérente. Conserver aussi une référence fixe pour l’analyse expérimentale si nous voulons mesurer les changements cumulés.

### Reproductibilité et déclenchement

DVC décrit les dépendances et réutilise les résultats inchangés. Il ne surveille pas tout seul la production. Le contrôleur ou GitHub Actions décide quand l’appeler. Une nouvelle fenêtre d’apprentissage, une date limite des labels ou un instantané de données doit apparaître dans les entrées versionnées de la pipeline.

Le succès de `dvc repro --pull` peut signifier que le cache a été réutilisé. Ce n’est ni la preuve d’un nouvel entraînement ni une décision d’amélioration du modèle. Le déploiement doit reprendre exactement l’artefact évalué, sans refaire l’entraînement pendant la construction de l’image.

## 5. Organisation proposée du dépôt

Arborescence à créer après accord du groupe. Les fichiers de la boucle avancée peuvent être ajoutés plus tard.

```text
fraud-mlops/
├── README.md
├── pyproject.toml
├── requirements-freeze.txt
├── params.yaml
├── dvc.yaml
├── .github/workflows/
│   ├── ci.yaml                 # Tests, reproduction et rapport de PR
│   └── deploy.yaml             # Publication d’une version approuvée
├── src/fraud_detection/
│   ├── data.py                 # Import ou génération, schéma
│   ├── features.py             # Variables historiques communes
│   ├── prepare.py              # Découpage temporel et données admissibles
│   ├── train.py
│   ├── evaluate.py
│   ├── build_reference.py
│   ├── service.py
│   ├── replay.py               # Horloge, transactions, labels retardés
│   ├── monitor.py
│   └── update_policy.py        # Stratégies et critères de promotion
├── tests/                      # Chronologie, labels, métriques et API
├── data/                       # Instantanés suivis par DVC
├── models/                     # Artefacts suivis par DVC
├── reports/
├── deploy/                     # Configuration de l’hébergement retenu
└── docs/                       # Architecture, protocole, sources et SMART
```

Le manifeste BentoML et les détails de packaging seront ajoutés selon la version retenue. Les journaux de rejeu sont stockés par expérience et période. DVC suit des instantanés fermés plutôt qu’un fichier de logs continuellement modifié.

## 6. Choix à trancher en groupe

| Choix | Proposition initiale |
| --- | --- |
| Dépôt | Un nouveau dépôt commun, séparé du labo personnel et des sources du guide |
| Données | Simulateur principal, ULB/Worldline dans une expérience séparée |
| Modèles | Scikit-learn : régression logistique puis forêt aléatoire |
| Packaging | BentoML + Docker, pour réutiliser le TP |
| Versionnement | Git + DVC + GCS, sans ajouter un second registre de modèles au départ |
| Monitoring | Evidently pour les distributions, calcul explicite de Recall@K, Precision@K et AP avec les labels disponibles |
| Calcul | CPU local ou runner GitHub, sans runner GPU dédié |
| Hébergement | Cloud Run proposé pour l’API conteneurisée ; GKE si Kubernetes est une exigence pédagogique confirmée |
| Travail à quatre | Issues, branches courtes, PR relues par un autre membre et conventions partagées |

Cloud Run est une option de service conteneurisé géré. Cette proposition simplifie l’exploitation du service mais ne constitue pas une estimation de coût. Le budget disponible et les contraintes du professeur sont à confirmer avant le choix définitif. Le Kickoff demande un déploiement cloud, sans imposer Kubernetes dans le texte consulté.

Pour commencer le squelette : définir d’abord le schéma des transactions, la requête API, les configurations et les étapes DVC `prepare → train → evaluate`, avec `build_reference` dépendant des données et du modèle. Ajouter un test de chronologie et un petit jeu de données de test. Le rejeu et le monitoring prolongent cette base.

## Références de conception

Dans le TP local :

* [1.4 : pipeline DVC](https://github.com/swiss-ai-center/a-guide-to-mlops/blob/main/docs/part-1-local-training-and-evaluation/chapter-14-reproduce-the-ml-experiment-with-dvc.md)
* [2.3 : reproduction en CI](https://github.com/swiss-ai-center/a-guide-to-mlops/blob/main/docs/part-2-move-to-the-cloud/chapter-23-reproduce-the-ml-experiment-in-a-cicd-pipeline.md)
* [3.6 : déploiement continu](https://github.com/swiss-ai-center/a-guide-to-mlops/blob/main/docs/part-3-serve-and-deploy/chapter-36-continuous-deployment-of-the-model-with-the-cicd-pipeline.md)
* [4.2 : référence et monitoring](https://github.com/swiss-ai-center/a-guide-to-mlops/blob/main/docs/part-4-monitor-and-maintain/chapter-42-detect-drift-locally-with-evidently-ai.md)
* [4.3 : collecte durable des logs](https://github.com/swiss-ai-center/a-guide-to-mlops/blob/main/docs/part-4-monitor-and-maintain/chapter-43-deploy-and-access-the-monitoring-on-kubernetes.md)
* [4.5 : décision après alerte](https://github.com/swiss-ai-center/a-guide-to-mlops/blob/main/docs/part-4-monitor-and-maintain/chapter-45-review-drift-alerts-and-decide-on-action.md)
* [5.4 : réentraînement avec de nouveaux labels](https://github.com/swiss-ai-center/a-guide-to-mlops/blob/main/docs/part-5-label-data-and-retrain/chapter-54-retrain-the-model-from-new-data-with-dvc.md)

Documentation officielle complémentaire : [DVC repro](https://doc.dvc.org/command-reference/repro), [BentoML et scikit-learn](https://docs.bentoml.com/en/latest/reference/bentoml/frameworks/sklearn.html), [Cloud Run](https://docs.cloud.google.com/run/docs/overview/what-is-cloud-run).
