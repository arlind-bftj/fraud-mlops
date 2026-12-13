# Nos trois objectifs SMART

| Objectif du séminaire | Comment on le vérifie |
| --- | --- |
| 1. Reproduire la baseline · 16 novembre | Relancer les 8 variantes avec 3 graines aléatoires, soit 24 entraînements. Dans le même environnement, l’écart entre les métriques doit rester inférieur ou égal à 0,001. |
| 2. Déployer et suivre l’API · échéance initiale du 30 novembre | Après 50 requêtes de préchauffage, envoyer 1 000 requêtes valides à 1 requête par seconde. Viser un temps de réponse p95 inférieur à 500 ms et moins de 1 % d’erreurs. Mesurer séparément le démarrage à froid. |
| 3. Comparer les trois stratégies · 14 décembre | Avec 100 alertes par jour, viser au moins 95 % du rappel de la stratégie hebdomadaire avec au moins 50 % de réentraînements en moins pour la stratégie sur alerte. On compte chaque candidat entraîné, même s’il est refusé. |

## Nos points de repère

Les trois objectifs SMART sont aujourd’hui vérifiés et atteints :

- Baseline (objectif 1) : sur la période de test initiale de 14 jours, le modèle retrouve 912 fraudes sur 1 220 avec 1 400 alertes, soit un Recall@100 de 74,8 % et une Precision@100 de 65,1 %. [Résultats de la baseline](../results/baseline/metrics.json)
- API Cloud Run (objectif 2) : sur 1 000 requêtes mesurées à 1 requête par seconde après 50 requêtes de préchauffage, le temps de réponse p95 est de 259,60 ms (sous le seuil de 500 ms) et le taux d’erreurs est de 0,10 % (1 timeout sur 1 000, sous le seuil de 1 %). Le démarrage à froid (cold start), mesuré séparément, est de 377,24 ms. [Déploiement Cloud Run](deploiement-cloud-run.md)
- Comparaison des stratégies (objectif 3) : l’objectif est atteint sur les 10 semaines finales. La stratégie sur alerte obtient 74,78 % de rappel avec 0 candidat entraîné, contre 74,96 % de rappel et 10 candidats entraînés (dont 6 refusés) pour la stratégie hebdomadaire. Elle garde donc 99,8 % du rappel hebdomadaire (pour une cible d’au moins 71,21 %, soit 95 % de l’hebdomadaire) avec 100 % de réentraînements en moins (pour un maximum de 5 candidats autorisés). [Résultats finaux](resultats-finaux.md)

On avait prévu 12 semaines au départ, puis on a retenu 10 semaines complètes encore inédites, du 17 juillet au 24 septembre 2018 inclus, en attendant les dernières confirmations jusqu’au 1er octobre inclus avant de calculer le rappel global. Les trois stratégies partent de la même forêt aléatoire et voient exactement les mêmes paiements. Un candidat remplace le modèle actif uniquement si son Recall@100 atteint au moins celui du modèle actif sur les mêmes sept jours confirmés réservés à la validation.

## Évolution depuis le séminaire du 16 novembre

Après le séminaire du 16 novembre, on a resserré nos cibles d’évaluation tout en ajustant la fenêtre finale à 10 semaines complètes inédites.

| Volet | Évolution depuis le séminaire | Résultat mesuré |
| --- | --- | --- |
| Baseline | Coquille « 18 » de la slide SMART du séminaire corrigée vers 24 entraînements reproductibles (8 variantes × 3 graines) | Recall@100 de 74,8 % (vs ≥ 50 %) et Precision@100 de 65,1 % (vs ≥ 40 %) |
| API Cloud Run | Seuil resserré de p90 < 500 ms et < 3 % d’erreurs à p95 < 500 ms et < 1 % d’erreurs | Validé dans les deux cas (p95 = 259,60 ms, 0,10 % d’erreurs, cold start 377,24 ms) |
| Réentraînement | Fenêtre ajustée de 12 à 10 semaines complètes inédites (+ 7 jours de confirmations) et seuil resserré de ≥ 85 % à ≥ 95 % du rappel hebdomadaire | Validé dans les deux cas (99,8 % du rappel hebdomadaire avec 0 candidat contre 10) |
