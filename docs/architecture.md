# Comment les paiements traversent notre système

Le premier bloc fonctionne depuis le séminaire. Les trois autres décrivent la suite. On les construira dans cet ordre pour pouvoir tester chaque étape avec la forêt déjà entraînée.

```mermaid
flowchart TB
    subgraph baseline["1. Entraînement et stockage · en place"]
        git["GitHub · code, paramètres et dvc.lock"] --> ci["GitHub Actions · lancer les tests"]
        ci --> dvc["DVC · préparer, entraîner et évaluer"]
        source["Paiements simulés du Handbook"] --> dvc
        dvc <-->|"Données, modèles et prédictions"| store[("Google Cloud Storage")]
        dvc --> results["Métriques et graphiques du séminaire"]
    end

    subgraph deploy["2. Mise en service · à construire"]
        image["BentoML et Docker · emballer le modèle évalué"] --> registry["Artifact Registry · conserver chaque image"]
        registry --> api["Cloud Run · servir un score et sa version"]
        api --> serviceHealth["Mesurer le temps de réponse et les erreurs"]
    end
    ci -->|"Après les tests"| image
    store -->|"Modèle et liste des variables"| image

    subgraph replay["3. Rejeu et suivi · à construire"]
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

    subgraph learning["4. Réentraînement · à construire"]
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

1. Une version qu’on peut retrouver. Sur `main`, GitHub Actions lance les tests, récupère les fichiers avec DVC et conserve les résultats sur GCS. Pour le déploiement, on reprendra le modèle évalué. Chaque image portera sa version pour pouvoir restaurer la précédente.
2. Le même calcul en local et dans le cloud. L’API recevra les variables déjà calculées pour un paiement. Elle renverra un score et la version du modèle. On vérifiera que l’API et le code local donnent le même score sur le même exemple. Pour le rejeu des dix semaines, chaque stratégie utilisera ce calcul en local sur CPU et conservera ses propres versions et son journal.
3. Deux moments pour mesurer. Le soir même, on connaît les scores et les 100 alertes choisies. Sept jours plus tard, les confirmations permettent de mesurer combien de fraudes on a retrouvées. Pour vérifier la chaîne, on rejouera d’abord le test du séminaire. On doit retrouver 912 fraudes dans 1 400 alertes.
4. Une décision avant chaque remplacement. On comparera le candidat et le modèle actif sur les mêmes sept jours déjà confirmés, gardés à part de l’entraînement. On enregistrera la décision, le nombre de réentraînements et leur durée pour répondre à notre question finale. [Objectifs SMART](objectifs-smart.md)
