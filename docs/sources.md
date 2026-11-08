# Petit état de l’art et cadrage du projet

Document de travail du 1 novembre 2026. Cette sélection de références fondatrices aide à définir le projet. Elle ne constitue pas une revue exhaustive des dernières méthodes. Les choix proposés ci-dessous sont nos hypothèses de travail, pas des résultats déjà obtenus.

## 1. Question du projet

Comment maintenir un détecteur de fraude sur des paiements par carte lorsque les données changent, avec un nombre limité d’alertes et de réentraînements ?

Nous comparerons un modèle fixe, un modèle réentraîné périodiquement et un modèle réentraîné après une alerte de dérive. Le sujet relève de l’apprentissage continu au sens opérationnel. Nous pouvons réentraîner entièrement un petit modèle par lots, sans implémenter un apprentissage après chaque transaction.

## 2. Ce que disent les références

### Comprendre le domaine

Lucas et Jurgovsky, *Credit card fraud detection using machine learning: A survey*, 2020, prépublication arXiv.

Cette synthèse présente les données, les agrégations, les modèles et les difficultés propres à la fraude. Elle aide à comprendre pourquoi le contexte des transactions et l’évolution des comportements comptent. Elle ne fournit pas un algorithme universellement meilleur.

Application proposée : commencer par une classification supervisée sur données tabulaires et des caractéristiques historiques simples. [Article](https://arxiv.org/html/2010.06479v1)

### Respecter les conditions réelles

Dal Pozzolo, Boracchi, Caelen, Alippi et Bontempi, *Credit Card Fraud Detection: A Realistic Modeling and a Novel Learning Strategy*, IEEE Transactions on Neural Networks and Learning Systems, 2018.

Cet article évalué par les pairs met en évidence trois difficultés : le déséquilibre entre fraudes et paiements légitimes, la dérive et le délai de confirmation des fraudes. Il tient aussi compte du nombre limité d’alertes examinées. Ses données industrielles ne sont pas celles du petit dataset public Kaggle.

Application proposée : respecter l’ordre temporel, limiter les alertes et simuler la disponibilité tardive des labels. [Texte des auteurs](https://dalpozz.github.io/static/pdf/TNNLS_2017.pdf) · [Notice de publication](https://search.usi.ch/publications/19357/credit-card-fraud-detection-a-realistic-modeling-and-a-novel-learning-strategy)

### Choisir les mesures

Saito et Rehmsmeier, *The Precision-Recall Plot Is More Informative than the ROC Plot When Evaluating Binary Classifiers on Imbalanced Datasets*, PLOS ONE, 2015.

Cet article évalué par les pairs explique l’intérêt des courbes précision-rappel lorsque la classe recherchée est rare. Il motive leur utilisation pour compléter les mesures opérationnelles.

Application proposée : mesurer la précision, le rappel et l’Average Precision. Ne pas prendre l’accuracy comme critère principal. [Article](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0118432)

### Passer à une pipeline

Carcillo et ses coauteurs, *SCARFF: a Scalable Framework for Streaming Credit Card Fraud Detection with Spark*, prépublication 2017.

Ce travail décrit un système de détection sur un flux de transactions, qui prend en compte la dérive et les retours différés. Il donne un exemple d’architecture complète. [Article](https://arxiv.org/abs/1709.08920)

Application proposée : reprendre la séparation entre données, prédiction, suivi et mise à jour. Pour notre volume, un script de rejeu et une API suffisent. Spark et Kafka ne sont pas nécessaires à la première itération.

## 3. Deux sources de données

### Source principale proposée : Fraud Detection Handbook

Le manuel de Le Borgne, Siblini, Lebichot et Bontempi fournit un simulateur documenté. L’exemple génère environ 1,75 million de transactions sur 183 jours, avec des clients, des terminaux, des montants et des scénarios de fraude.

Son intérêt est la possibilité de reproduire les expériences et de contrôler les scénarios. Sa limite est son caractère synthétique. Une évolution des scénarios ne garantit pas une dégradation du modèle : nous devrons la mesurer.

Accès : [simulateur et explications](https://fraud-detection-handbook.github.io/fraud-detection-handbook/Chapter_3_GettingStarted/SimulatedDataset.html) · [données brutes](https://github.com/Fraud-Detection-Handbook/simulated-data-raw) · [données transformées](https://github.com/Fraud-Detection-Handbook/simulated-data-transformed).

Pour démarrer, utiliser les données brutes ou générer un volume réduit en conservant plusieurs mois et suffisamment de fraudes. Fixer la graine aléatoire et conserver les paramètres. Exclure des entrées du modèle le label `TX_FRAUD` et l’indicateur de scénario `TX_FRAUD_SCENARIO`.

### Source complémentaire : ULB / Worldline

Le dataset public *Credit Card Fraud Detection* contient 284 807 transactions réelles anonymisées, dont 492 fraudes, sur deux jours en septembre 2013. Il comprend notamment `Time`, `Amount`, les composantes anonymisées `V1` à `V28` et le label `Class`.

Il convient à un test complémentaire de classification déséquilibrée. Les deux jours disponibles et l’absence d’identifiants client exploitables le rendent moins adapté à notre étude des mises à jour sur plusieurs mois. Nous entraînerions un modèle séparé, car ses variables diffèrent de celles du simulateur.

Accès : [publication ULB sur Kaggle](https://www.kaggle.com/datasets/mlg-ulb/creditcardfraud) · [notice de provenance](https://berd-platform.de/records/qcqqe-g6q16).

Les pages et dépôts ont été repérés. Les fichiers complets n’ont pas été téléchargés ni testés ici. Avant intégration, relever la version, la licence et les conditions de redistribution de chaque source. Le manuel est une ressource pratique, distincte des articles scientifiques ci-dessus.

## 4. Préparer les données

Une ligne reste une transaction. On ajoute des informations sur son contexte, plutôt que de remplacer toutes les transactions par des totaux journaliers.

Exemples : heure, jour de la semaine, nombre de transactions précédentes du client et montant moyen sur les 1, 7 et 30 derniers jours. Les identifiants servent d’abord à regrouper les historiques.

Le Handbook décrit ce type de transformation et un risque par terminal calculé avec des labels retardés. Pour notre baseline, commencer sans cette dernière variable simplifie la gestion des délais. [Préparation des variables](https://fraud-detection-handbook.github.io/fraud-detection-handbook/Chapter_3_GettingStarted/BaselineFeatureTransformation.html)

Tous les calculs doivent respecter les informations disponibles à la date de prédiction. Ajuster la normalisation uniquement sur l’entraînement. Garder la proportion naturelle des fraudes dans la validation et le test. Si un rééchantillonnage est essayé, l’appliquer seulement à l’entraînement.

## 5. Première itération avant le séminaire

Les éléments suivants sont une proposition à valider après exploration.

1. Examiner le volume, les valeurs manquantes et le nombre de fraudes par jour.
2. Définir des périodes chronologiques pour l’entraînement, la validation et le test final. Prévoir de l’historique pour les agrégations et un délai simulé des labels, par exemple sept jours. Ce délai est une hypothèse, pas une règle bancaire universelle.
3. Entraîner une régression logistique comme baseline. Ajouter éventuellement une forêt aléatoire pour vérifier qu’un modèle trop simple ne masque pas le signal.
4. Choisir le modèle et les paramètres sur la validation. Fixer ensuite l’algorithme pour comparer les stratégies de mise à jour.
5. Rejouer une période de développement avec le modèle fixe. Prédire d’abord, révéler les labels après le délai, puis mesurer les résultats.
6. Versionner les données et le modèle, automatiser préparation, entraînement et évaluation avec DVC, puis exposer une API et journaliser les prédictions.

Le Handbook propose des protocoles temporels avec délais de labels qui peuvent servir de base à l’implémentation. [Validation temporelle](https://fraud-detection-handbook.github.io/fraud-detection-handbook/Chapter_5_ModelValidationAndSelection/ValidationStrategies.html)

Pour le séminaire, montrer une requête API, les résultats de la baseline et une courbe des performances par période. La comparaison complète des stratégies reste l’objectif des itérations suivantes.

## 6. Mesures proposées

| Mesure | Interprétation |
| --- | --- |
| Recall@K quotidien | Fraudes présentes dans les K transactions les mieux classées, divisées par le nombre total de fraudes du jour |
| Precision@K quotidien | Fraudes parmi les K transactions sélectionnées, divisées par K |
| Average Precision (AP) | Résumé de la courbe précision-rappel, sans choisir un seuil unique |
| Nombre et durée des réentraînements | Effort nécessaire pour maintenir la qualité |
| Latence p95 et taux d’erreur API | Qualité technique du service |

Choisir K selon le volume du simulateur et le garder identique entre stratégies. Si un jour contient moins de K transactions, utiliser le nombre réellement sélectionné. Si aucune fraude n’est présente, signaler le rappel comme non défini. Rapporter aussi les effectifs et un bilan sur toute la période.

Nous proposons une sélection quotidienne après scoring. Cela correspond à une file de vérification par lots, pas à un blocage instantané des paiements. AP et aire trapézoïdale sous la courbe précision-rappel ne sont pas exactement identiques : nommer explicitement la mesure calculée.

## 7. Suite du projet et limites

Après la baseline, comparer un réentraînement périodique et un déclenchement par dérive, avec la même fenêtre d’entraînement et les mêmes labels disponibles. Définir le détecteur et ses seuils sur la période de développement. Une alerte sur les données propose un entraînement, elle ne prouve pas que la qualité a baissé.

Chaque candidat est évalué sur une fenêtre récente de validation dont les labels sont connus, distincte de ses données d’entraînement. Conserver l’ancien modèle si les critères de promotion échouent. Le protocole de rejeu final est figé avant de voir les résultats futurs. Des labels passés peuvent devenir utilisables au fil du rejeu selon le délai convenu.

Inclure un scénario sans changement, puis un changement contrôlé. Répéter les simulations avec plusieurs graines pour éviter une conclusion fondée sur un seul tirage. Ne pas promettre que la stratégie déclenchée par dérive sera meilleure.

Objectif de séminaire proposé : disposer d’une baseline reproductible, d’une API cloud et d’un rapport chronologique contenant les métriques définies. La date exacte et un budget cloud restent à fixer avec le groupe. Les objectifs chiffrés de performance seront déterminés après la première exploration.
