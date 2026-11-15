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

La pipeline DVC locale et les tests GitHub sont en place. La CI sur main récupère les fichiers DVC, lance les étapes nécessaires et sauvegarde les artefacts avec des identifiants Google temporaires. Le stockage GCS fonctionne avec un envoi et une restauration vérifiés depuis une copie neuve. API et monitoring restent à construire.

On part sur le réentraînement par lots proposé dans les notes du groupe. Chaque semaine ou après une alerte, on entraînera un candidat avec les labels disponibles. On comparera ce candidat au modèle actif avant tout remplacement.

[Guide du TP](https://github.com/swiss-ai-center/a-guide-to-mlops)
