# Nos objectifs SMART

Premier jet à affiner en groupe. On doit compléter les dates du séminaire et du rendu final.

## Avant le séminaire

1. Une semaine avant, préparer au moins 90 jours simulés et documenter les variables, les périodes, le délai des labels et K. On fournit le nombre de fraudes par période et les contrôles qui évitent d’utiliser le futur.
2. Avant la présentation, comparer une régression logistique et une forêt aléatoire avec Recall@K, Precision@K et Average Precision. Un autre membre doit pouvoir relancer la pipeline avec un écart de métriques inférieur à 0,001 dans le même environnement.
3. Déployer une API et tester 100 requêtes valides après préchauffage. On vise au moins 99 réponses réussies et une latence p95 sous une seconde. On conserve les logs et on mesure séparément le démarrage à froid.

## Avant le rendu final

4. Une semaine avant, comparer les trois stratégies sur deux scénarios et trois graines, soit 18 exécutions. On utilise un scénario témoin et un changement contrôlé. On rapporte les métriques et le nombre et la durée des réentrainements.
5. Démontrer trois cas de gestion des versions. Un candidat est accepté, un candidat est refusé et on restaure un ancien modèle. On conserve les résultats qui justifient chaque décision.

Si on a le temps, on ajoute une expérience séparée sur ULB / Worldline.

Les 90 jours et les seuils techniques sont des propositions. On ne promet pas de gain de détection avant les premiers essais. Il reste à fixer les responsables, les dates, les critères de remplacement et le budget cloud disponible.
