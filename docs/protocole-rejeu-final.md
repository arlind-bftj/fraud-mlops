# Protocole du rejeu final

Les règles du rejeu final sont figées dans [`configs/final_replay.yaml`](../configs/final_replay.yaml) avant d'ouvrir la période finale (#27). Le rejeu des 10 semaines (#28) utilise **uniquement la version marquée par le tag `final-replay-v1`**. Ce tag est posé sur le commit dont la vérification sur la période connue a réussi. Ses résultats sont écrits dans la [release `final-replay-v1`](https://github.com/arlind-bftj/fraud-mlops/releases/tag/final-replay-v1).

Avant chaque lancement, `fraud_detection.final_replay` vérifie que `params.yaml`, le code et le modèle de départ appliquent exactement ce protocole. Au moindre écart, il s'arrête et indique la valeur en cause.

## Règles figées

| Élément | Valeur |
| --- | --- |
| Données | Fraud-Detection-Handbook, révision `6e67dbd0a3bf…`, historique depuis le 1er avril 2018 |
| Modèle de départ | `models/baseline.joblib`, SHA-256 `cd962613661d0c86b77489a60a3b99674048b3b8885d8d91989214de25cecacd` |
| Période de vérification | 3 au 16 juillet 2018 |
| Période finale | 17 juillet au 24 septembre 2018 (10 semaines), labels attendus jusqu'au 1er octobre inclus |
| Délai des labels | 7 jours |
| Budget | 100 alertes par jour |
| Données d'un candidat | 28 jours d'entraînement, puis les 7 derniers jours entièrement confirmés pour la validation (#21) |
| Candidat | Même forêt et mêmes 16 colonnes que le séminaire (#22) |
| Remplacement | Le candidat remplace le modèle actif si son Recall@100 est supérieur ou égal sur les mêmes 7 jours confirmés (#23) |
| Stratégie fixe | La forêt de départ sert pendant toute la période |
| Stratégie hebdomadaire | Un candidat tous les 7 jours, à partir du premier jour (#24) |
| Stratégie sur alerte | Un candidat quand le rappel des 7 derniers jours confirmés passe plus de 5 points sous 75,94 % (423 sur 557 en validation), puis 7 jours confirmés d'attente (#25, #26) |
| Objectif SMART 3 | Alerte : au moins 95 % du rappel hebdomadaire avec au moins 50 % de candidats entraînés en moins, chaque candidat comptant même s'il est refusé |

## Commandes

Sur un environnement vierge, on installe d'abord les dépendances puis le paquet local pour que `fraud_detection` soit reconnu par Python :

```bash
pip install -r requirements-freeze.txt
pip install -e . --no-deps
```

Les trois stratégies utilisent les mêmes données et écrivent le même format de résultat : `scores.csv`, `alerts.csv`, `daily.csv`, `decisions.jsonl`, `report.json` et `final_summary.json`.

```bash
# Période connue
python -m fraud_detection.final_replay --strategy fixed --mode verification
python -m fraud_detection.final_replay --strategy weekly --mode verification
python -m fraud_detection.final_replay --strategy alert --mode verification

# Période finale, une seule fois, dans #28
python -m fraud_detection.final_replay --strategy fixed --mode comparison --confirm-final-period
python -m fraud_detection.final_replay --strategy weekly --mode comparison --confirm-final-period
python -m fraud_detection.final_replay --strategy alert --mode comparison --confirm-final-period

# Tableau comparatif des trois résumés
python -m fraud_detection.final_replay --compare results/final-replay/
```

Sur GitHub, le workflow **Final replay** lance les trois stratégies en parallèle, archive chaque résultat sous `gs://mlops-baftiju-bucket/fraud-mlops/final-replay/<mode>/<identifiant>/<stratégie>/`, puis affiche le tableau comparatif dans le résumé de l'exécution. Pour #28, choisir le tag `final-replay-v1` dans « Use workflow from », le mode `comparison` et cocher la confirmation.
