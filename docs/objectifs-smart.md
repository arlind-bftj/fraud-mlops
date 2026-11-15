# Notre SMART à valider ensemble

| Date | Objectif | Mesure |
| --- | --- | --- |
| 16 novembre | Présenter une baseline reproductible | Comparer deux modèles sur la validation et mesurer le modèle choisi sur un test séparé |
| 30 novembre | Déployer une API et la surveiller | Viser p95 sous 200 ms et moins de 1 % d’erreurs sur une charge à fixer avec le groupe |
| 7 décembre | Contrôler le remplacement | Accepter le candidat si son Recall@100 est au moins égal au modèle actuel sur une même semaine labellisée séparée de l’entraînement |
| 14 décembre | Comparer les trois stratégies sur 12 semaines | Mesurer Recall@100, Precision@100, AP, le nombre et la durée des réentraînements |

La baseline améliorée retrouve 74,8 % des fraudes avec 100 alertes par jour sur le test du 3 au 16 juillet. La forêt initiale retrouve 34,8 % sur cette même période. On fixe les critères des stratégies avant leur comparaison et on mesure le gain réel du réentraînement.

On peut garder 50 % de réentraînements en moins comme ambition face à la stratégie hebdomadaire. Il reste à fixer la perte de rappel acceptable. Les 200 ms se mesurent après préchauffage, avec le démarrage à froid présenté séparément.

Pour le séminaire on montre ce qui fonctionne et on explique ce qu’il reste à construire. Les trois stratégies et le changement contrôlé ne sont pas encore implémentés.
