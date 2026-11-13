# Articles utiles

On s’appuie sur ces références pour construire notre méthode. Les seuils et les objectifs chiffrés restent nos choix de projet.

1. [Lucas et Jurgovsky 2020](https://arxiv.org/abs/2010.06479) présente les méthodes et les difficultés de la fraude. On retient l’intérêt du contexte et de l’historique. C’est une synthèse en prépublication.
2. [Dal Pozzolo et al 2018](https://dalpozz.github.io/static/pdf/TNNLS_2017.pdf) étudie la rareté des fraudes, la dérive et les confirmations tardives. On retient une évaluation chronologique avec un budget limité d’alertes. Article publié dans IEEE TNNLS.
3. [Saito et Rehmsmeier 2015](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0118432) explique l’intérêt des mesures précision et rappel sur des classes déséquilibrées. Article publié dans PLOS ONE.
4. [SCARFF](https://arxiv.org/abs/1709.08920) donne un exemple de système complet sur un flux de transactions. On reprend la séparation entre prédiction, suivi et mise à jour sans ajouter Spark pour notre volume.

## Ressources pratiques

Le [Handbook](https://fraud-detection-handbook.github.io/fraud-detection-handbook/Chapter_3_GettingStarted/SimulatedDataset.html) fournit un simulateur avec environ 1,75 million de transactions sur 183 jours dans son exemple. Nos conclusions resteront limitées aux scénarios simulés.

Les [données brutes](https://github.com/Fraud-Detection-Handbook/simulated-data-raw) sont disponibles. Le guide explique aussi les [agrégations](https://fraud-detection-handbook.github.io/fraud-detection-handbook/Chapter_3_GettingStarted/BaselineFeatureTransformation.html) et la [validation temporelle](https://fraud-detection-handbook.github.io/fraud-detection-handbook/Chapter_5_ModelValidationAndSelection/ValidationStrategies.html).

Le dataset [ULB / Worldline](https://www.kaggle.com/datasets/mlg-ulb/creditcardfraud) contient 284 807 transactions réelles anonymisées dont 492 fraudes sur deux jours. On l’utilise pour un test complémentaire de classification, pas pour étudier plusieurs mois de dérive.

On utilise les données officielles à la révision `6e67dbd0a3bfe0d7ec33abc4bce5f37cd4ff0d6a`. Les empreintes des fichiers sont dans `results/baseline/run.json`. Notre code est écrit pour ce projet sans recopier les notebooks du Handbook.
