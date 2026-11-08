# Détecteur de fraude : fiche pratique

**Objectif :** classer les paiements suspects pour préparer une liste quotidienne de transactions à vérifier, puis comparer trois stratégies : modèle fixe, réentraînement périodique et réentraînement déclenché par dérive.

## Ce que les articles nous apprennent

| Source | Point important | Application dans notre projet |
| --- | --- | --- |
| [Lucas et Jurgovsky, 2020](https://arxiv.org/abs/2010.06479), synthèse en prépublication | Le contexte et l’historique des paiements apportent des informations utiles | Ajouter des variables sur les transactions précédentes du client |
| [Dal Pozzolo et al., 2018](https://dalpozz.github.io/static/pdf/TNNLS_2017.pdf), article évalué par les pairs | Fraudes rares, comportements changeants, confirmations tardives et capacité de vérification limitée | Respecter la chronologie, simuler le délai des labels et fixer un budget d’alertes |
| [Saito et Rehmsmeier, 2015](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0118432), article évalué par les pairs | Les mesures précision-rappel sont utiles lorsque la classe recherchée est rare | Mesurer les fraudes retrouvées et les fausses alertes, pas seulement l’accuracy |

Ces sources justifient le protocole. Les modèles, fenêtres et délais ci-dessous sont nos choix de départ, à valider expérimentalement.

## Classes, variables et modèles prioritaires

**Deux classes à apprendre : `0 = paiement légitime`, `1 = fraude`.** Garder les deux classes pour apprendre à les distinguer. Les différents scénarios de fraude servent à analyser les erreurs, sans devenir des classes supplémentaires au départ.

| Priorité | Informations à utiliser |
| --- | --- |
| Première version | Montant, heure, jour de la semaine |
| Contexte du client | Nombre et montant moyen des paiements précédents sur 1, 7 et 30 jours |
| Plus tard | Risque historique du terminal, calculé seulement avec les fraudes déjà confirmées |

Les identifiants client et terminal servent à construire les historiques. Le label et le champ `TX_FRAUD_SCENARIO` du simulateur sont exclus des entrées. Une ligne reste une transaction. [Exemples d’agrégations du Handbook](https://fraud-detection-handbook.github.io/fraud-detection-handbook/Chapter_3_GettingStarted/BaselineFeatureTransformation.html)

**Modèles proposés :** entraîner nous-mêmes une régression logistique, puis une forêt aléatoire comme comparaison. Ils permettent de commencer sur CPU. Choisir le modèle sur la validation, puis garder le même algorithme pour comparer les stratégies de réentraînement. Tester éventuellement une pondération des classes à l’entraînement. Garder la proportion naturelle des fraudes dans la validation et le test.

## Mesures à retenir

K représente le nombre de transactions que l’on accepte de vérifier chaque jour. Il est fixé avant la comparaison et identique pour les trois stratégies.

| Mesure | Question à laquelle elle répond |
| --- | --- |
| **Recall@K** | Quelle part de toutes les fraudes du jour retrouve-t-on dans les K alertes ? |
| **Precision@K** | Quelle part des K alertes correspond réellement à une fraude ? |
| **Average Precision (AP)** | Le modèle classe-t-il globalement les fraudes avant les paiements légitimes ? |
| Nombre et durée des réentraînements | Quel effort demande chaque stratégie ? |
| Latence p95 et taux d’erreur API | Le service répond-il assez vite et correctement ? |

AP résume la courbe précision-rappel. Afficher aussi le nombre de fraudes par période. Un jour sans fraude a un rappel non défini. Avec moins de K transactions, utiliser le nombre réellement sélectionné pour la précision.

## Données retenues

**Principal : [simulateur du Fraud Detection Handbook](https://fraud-detection-handbook.github.io/fraud-detection-handbook/Chapter_3_GettingStarted/SimulatedDataset.html).** Plusieurs mois, historiques client et terminal, scénarios contrôlables. Adapté à notre comparaison temporelle. Les conclusions restent limitées aux simulations.

**Complément : [ULB / Worldline](https://www.kaggle.com/datasets/mlg-ulb/creditcardfraud).** Transactions réelles anonymisées sur deux jours. Utiliser les variables disponibles, notamment `V1` à `V28` et `Amount`, avec `Class` comme cible. Entraîner un modèle séparé. Ce dataset sert au test de classification, pas à prouver une adaptation sur plusieurs mois.

## Règles pour une expérience crédible

1. Séparer entraînement, validation et évaluation dans l’ordre du temps. Calculer les historiques sans données futures et ajuster la normalisation sur l’entraînement uniquement.
2. Simuler la confirmation tardive des labels, par exemple après sept jours. Ce délai est une hypothèse documentée, pas une règle universelle.
3. Tester d’abord le modèle fixe. Une dérive des données ne prouve pas une baisse de qualité.
4. Évaluer un candidat sur des données connues distinctes de son entraînement avant de le promouvoir. Fixer le protocole avant le rejeu final.
5. Versionner données, paramètres et modèles. Pour le séminaire : pipeline reproductible, API cloud, journalisation et courbes de résultats.

[Protocole temporel de référence](https://fraud-detection-handbook.github.io/fraud-detection-handbook/Chapter_5_ModelValidationAndSelection/ValidationStrategies.html)
