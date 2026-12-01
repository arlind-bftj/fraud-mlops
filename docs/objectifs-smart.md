# Nos trois objectifs SMART

| Objectif du séminaire | Comment on le vérifie |
| --- | --- |
| 1. Reproduire la baseline · 16 novembre | Relancer les 8 variantes avec 3 graines aléatoires, soit 24 entraînements. Dans le même environnement, l’écart entre les métriques doit rester inférieur ou égal à 0,001. |
| 2. Déployer et suivre l’API · échéance initiale du 30 novembre | Après 50 requêtes de préchauffage, envoyer 1 000 requêtes valides à 1 requête par seconde. Viser un temps de réponse p95 inférieur à 500 ms et moins de 1 % d’erreurs. Mesurer séparément le démarrage à froid. |
| 3. Comparer les trois stratégies · 14 décembre | Avec 100 alertes par jour, viser au moins 95 % du rappel de la stratégie hebdomadaire avec au moins 50 % de réentraînements en moins pour la stratégie sur alerte. On compte chaque candidat entraîné, même s’il est refusé. |

## Nos points de repère

Le résultat du séminaire est de 912 fraudes retrouvées sur 1 220, avec 1 400 alertes. Le Recall@100 vaut 74,8 % et la Precision@100 vaut 65,1 %. Les mesures de l’API et la comparaison des stratégies restent à faire. [Résultats de la baseline](../results/baseline/metrics.json)

Le 7 décembre est le jalon de l’objectif 3. On accepte un nouveau modèle si son Recall@100 atteint au moins celui du modèle actif sur les mêmes sept jours labellisés, réservés à la validation.

On avait annoncé 12 semaines au séminaire. On a retenu 10 semaines complètes encore inédites, du 17 juillet au 24 septembre 2018 inclus. Les stratégies partent de la même forêt et voient les mêmes paiements. On attend les derniers labels jusqu’au 1er octobre inclus avant de calculer le rappel sur toute la période.

Par exemple, si la stratégie hebdomadaire atteint 80 % de rappel avec 10 réentraînements, la stratégie sur alerte doit atteindre au moins 76 % avec 5 réentraînements au maximum.
