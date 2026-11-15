# Nos trois objectifs SMART

| Date | Objectif | Mesure |
| --- | --- | --- |
| 16 novembre | Conserver une baseline reproductible | Deux modèles, huit variantes et trois graines. Écart des métriques ≤ 0,001 après relance dans le même environnement |
| 30 novembre | Déployer une API et la surveiller | Cibles p95 < 500 ms et moins de 1 % d’erreurs sur 1 000 requêtes valides à 1 requête par seconde après 50 requêtes de préchauffage |
| 14 décembre | Comparer les trois stratégies avec validation avant remplacement | Trois stratégies sur 12 semaines. Viser au moins 95 % du rappel hebdomadaire avec au moins 50 % de réentraînements en moins |

La baseline retrouve 74,8 % des fraudes avec une précision de 65,1 % sur le test du 3 au 16 juillet et 100 alertes par jour. Ces mesures servent de point de départ. Les cibles API et continuous learning restent à tester.

Le contrôle avant remplacement est un jalon du troisième objectif prévu pour le 7 décembre. On accepte le candidat si son Recall@100 est au moins égal au modèle actif sur sept jours labellisés séparés de l’entraînement.

On garde le même modèle, les mêmes variables, fenêtres et 100 alertes pour comparer les stratégies. Les labels arrivent après sept jours. On mesure aussi AP, le nombre et la durée des réentraînements. Le démarrage à froid de l’API se mesure séparément.
