# Ce qu’on retient pour démarrer

On apprend deux classes. `0` correspond à un paiement légitime et `1` à une fraude.

## Données et modèles

On commence avec le [simulateur du Handbook](https://fraud-detection-handbook.github.io/fraud-detection-handbook/Chapter_3_GettingStarted/SimulatedDataset.html) pour rejouer plusieurs mois. Le dataset réel [ULB / Worldline](https://www.kaggle.com/datasets/mlg-ulb/creditcardfraud) servira de complément avec un modèle séparé. Il couvre seulement deux jours.

On entraine une régression logistique puis une forêt aléatoire sur CPU. On choisit sur la validation avant de comparer les stratégies de réentrainement.

On garde le montant, l’heure, le jour et l’historique du client. On peut calculer le nombre et le montant moyen des paiements précédents sur 1, 7 et 30 jours. Le label et le scénario de fraude ne sont jamais des entrées.

## Mesures

1. Recall@K indique la part des fraudes du jour retrouvées dans les K alertes.
2. Precision@K indique la part de vraies fraudes dans ces alertes.
3. Average Precision résume la qualité du classement sans choisir un seuil unique.
4. On mesure aussi le nombre et la durée des réentrainements, la latence et les erreurs de l’API.

On fixe le même K pour chaque stratégie. Sans fraude un jour donné, le rappel est non défini. Avec moins de K transactions, on utilise le nombre réellement sélectionné pour calculer la précision.

On conserve la proportion naturelle de fraudes dans la validation et le test. On ne se base pas uniquement sur l’accuracy car les transactions légitimes sont beaucoup plus nombreuses.

[Articles qui motivent ces choix](sources.md)
