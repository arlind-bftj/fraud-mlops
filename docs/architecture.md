# Comment les paiements traversent notre système

Les quatre blocs ci-dessous sont tous en place. Le premier permet d’entraîner et de stocker la forêt aléatoire de départ, puis les trois suivants assurent la mise en service de l’API, le rejeu jour par jour des paiements et le réentraînement du modèle.

```mermaid
flowchart TB
    subgraph baseline["1. Entraînement et stockage · en place"]
        git["GitHub · code, paramètres et dvc.lock"] --> ci["GitHub Actions · lancer les tests"]
        ci --> dvc["DVC · préparer, entraîner et évaluer"]
        source["Paiements simulés du Handbook"] --> dvc
        dvc <-->|"Données, modèles et prédictions"| store[("Google Cloud Storage")]
        dvc --> results["Métriques et graphiques du séminaire"]
    end

    subgraph deploy["2. Mise en service · en place"]
        image["BentoML et Docker · emballer le modèle évalué"] --> registry["Artifact Registry · conserver chaque image"]
        registry --> api["Cloud Run · servir un score et sa version"]
        api --> serviceHealth["Mesurer le temps de réponse et les erreurs"]
    end
    ci -->|"Après les tests"| image
    store -->|"Modèle et liste des variables"| image

    subgraph replay["3. Rejeu et suivi · en place"]
        day["Lire les paiements dans l’ordre"] --> features["Calculer les variables avec le passé"]
        day --> labels["Libérer les confirmations après 7 jours"]
        labels --> features
        features --> score["Calculer les scores avec le modèle actif"]
        score --> journal["Journal de la stratégie · tous les scores et leur version"]
        journal --> alerts["Retenir 100 alertes en fin de journée"]
        journal --> trends["Comparer les scores à la période de développement"]
        alerts --> metrics["Calculer rappel, précision et AP"]
        journal --> metrics
        labels --> metrics
    end
    store -->|"Paiements"| day
    store -->|"Forêt de départ"| score
    features -.->|"Exemple pour tester l’API"| api
    journal -->|"Archiver le rejeu"| store

    subgraph learning["4. Réentraînement · en place"]
        policy{"Faut-il entraîner un candidat ?"}
        policy -->|"Modèle fixe ou aucun déclenchement"| keep["Continuer avec le modèle actif"]
        policy -->|"Échéance ou alerte"| train["Entraîner une forêt sur les données confirmées"]
        train --> gate{"Rappel au moins égal sur 7 jours de validation ?"}
        gate -->|"Non"| keep
        gate -->|"Oui"| active["Activer le candidat pour cette stratégie"]
    end
    day -->|"Calendrier"| policy
    metrics -->|"Rappel observé"| policy
    labels --> train
    active -->|"Prochains paiements"| score
    active -->|"Sauvegarder la version"| store
```

## Ce qui relie les étapes

1. Une version qu’on peut retrouver. Sur `main`, GitHub Actions lance les tests, récupère les fichiers avec DVC et conserve les résultats sur Google Cloud Storage (GCS). Pour le déploiement, on reprend le modèle évalué et chaque image porte sa propre version afin de pouvoir restaurer la précédente si besoin.
2. Le même calcul en local et dans le cloud. L’API reçoit les variables déjà calculées pour un paiement et renvoie un score de risque ainsi que la version du modèle. On vérifie que l’API et le code local donnent exactement le même score sur un même paiement de référence. Pour le rejeu des dix semaines, chaque stratégie applique ce calcul en local sur CPU et conserve ses propres versions et son journal.
3. Deux moments pour mesurer. Le soir même, on connaît les scores et les 100 alertes choisies. Sept jours plus tard, les confirmations arrivent et permettent de mesurer combien de fraudes on a retrouvées. Pour vérifier la chaîne avant la période finale, on rejoue d’abord la période de test connue, sur laquelle on retrouve les 912 fraudes dans 1 400 alertes.
4. Une décision avant chaque remplacement. On compare le modèle candidat et le modèle actif sur les mêmes sept jours déjà confirmés, gardés à part de l’entraînement. On enregistre chaque décision, le nombre de réentraînements et leur durée pour répondre à notre question finale. [Objectifs SMART](objectifs-smart.md) · [Résultats finaux](resultats-finaux.md)
