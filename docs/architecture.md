# Notre architecture

On reprend GitHub, DVC, BentoML et le monitoring du TP. Ce schéma décrit ce qu’on veut construire, pas des services déjà déployés.

```mermaid
flowchart TB
    subgraph DEV["Développement et intégration"]
        G["GitHub : code, paramètres, métadonnées DVC"]
        CI["GitHub Actions : tests et rapport de PR"]
        P["DVC sur CPU : préparer, entraîner, évaluer"]
        V["Validation et choix du modèle"]
        G --> CI --> P --> V
        V --> R["Rapport CML / artefact de CI"]
    end
    S[("GCS : données et modèles versionnés par DVC")]
    S --> P
    P --> S
    V -->|"version approuvée"| B["BentoML + Docker"]
    B --> REG[("Artifact Registry : image versionnée")]
    subgraph CLOUD["Cloud : hébergement à confirmer"]
        API["API de scoring : prétraitement et modèle"]
    end
    REG -->|"déploiement CI/CD"| API
    S --> REPLAY["Rejeu chronologique et calcul des variables"]
    REPLAY -->|"transactions enrichies sans label"| API
    API -->|"scores et version"| OUT["Collecteur : prédictions et top K quotidien"]
    REPLAY -->|"labels rendus disponibles après délai"| LABELS[("Labels disponibles")]
    OUT --> LOGS[("GCS : journaux de rejeu")]
    LOGS --> MON["Monitoring : dérive, qualité et performances"]
    LABELS --> MON
    P --> REF[("Référence de monitoring versionnée")]
    REF --> MON
    MON --> REPORT["Rapports et courbes"]
```

## Les choix importants

1. On prépare les données et on entraine sur CPU. DVC conserve les versions des données et des modèles dans GCS.
2. Le script de rejeu calcule les historiques avec les paiements précédents. L’API reçoit ces variables sans le label et renvoie un score avec la version du modèle.
3. On garde les prédictions puis on les compare aux labels quand ils deviennent disponibles. On calcule les K alertes à la fin de chaque journée simulée.
4. On surveille les données, les résultats et les erreurs. Une alerte de dérive ne prouve pas que le modèle est moins bon.
5. Plus tard, on entraine un candidat et on le compare au modèle actuel sur une validation séparée. On déploie seulement la version acceptée et on conserve la précédente.

On utilise le même calcul de variables pour préparer les données et rejouer les transactions. Chaque stratégie garde son propre modèle et ses résultats.

Pour commencer, on veut `prepare → train → evaluate`, une API et un rapport. Cloud Run ou Kubernetes reste à choisir en groupe. On n’a pas besoin de GPU ni de Label Studio pour cette première version.

DVC peut réutiliser un résultat déjà calculé. Une CI réussie ne veut donc pas forcément dire qu’on a réentrainé le modèle. On déploie exactement le modèle évalué.

[Guide du TP](https://github.com/swiss-ai-center/a-guide-to-mlops)
