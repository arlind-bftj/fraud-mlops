# Notre première itération MLOps

```mermaid
flowchart LR
    G["GitHub code paramètres et dvc.lock"] --> A["GitHub Actions tests puis DVC sur CPU"]
    A --> P["Téléchargement et préparation"]
    P --> T["Entraînement et choix sur validation"]
    T --> E["Évaluation et diagnostic"]
    S[("GCS données modèles et prédictions")] -->|"dvc pull"| A
    A -->|"dvc push"| S
    E --> R["Résultats et graphiques GitHub et GCS"]
```

On peut lancer `dvc repro` en local. Sur main, GitHub Actions récupère les fichiers avec `dvc pull`, lance les étapes nécessaires puis sauvegarde avec `dvc push`. Google fournit des identifiants temporaires limités au dossier `fraud-mlops`.

On compare huit variantes sur trois graines. Le meilleur rappel moyen sur validation détermine la variante, puis on évalue son modèle de graine 42 sur le test. Les historiques utilisent les paiements passés et les labels disponibles après sept jours.

DVC conserve les données, les deux modèles et les prédictions. Git conserve le code, les paramètres, le verrou et les petits résultats. Le dossier GCS `fraud-mlops/runs` garde le compte rendu des exécutions de CI.

Pour la suite on ajoutera l’API, le monitoring et les déclencheurs de réentraînement. On comparera alors le modèle fixe, le calendrier hebdomadaire et le déclenchement par dérive.
