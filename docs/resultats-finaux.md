# Résultats finaux des trois stratégies

Objectif SMART 3 sur les 10 semaines finales : atteint. Les verdicts par cible sont détaillés plus bas.

## Période et données sources

- Paiements notés du 2018-07-17 au 2018-09-24 (70 jours), confirmations jusqu'au 1er octobre 2018 inclus.
- Les trois stratégies couvrent les mêmes 670 832 paiements (empreinte des identifiants `7ed0d0ba0ba3`).
- Rejeu `final-comparison-49097662762-1`, commit `4d48bc86da80ca7b543da112354343fb198d14b9`, protocole v1 (`a1a7ab777e9a`), tag `final-replay-v1`.
- Sorties et manifeste : `gs://mlops-baftiju-bucket/fraud-mlops/final-replay/comparison/final-comparison-49097662762-1/archive/`. Formules du bilan : #18 (`fraud_detection.confirmed`).

## Résultats par stratégie

| Stratégie | Fraudes détectées | Recall@100 | Precision@100 | AP | Candidats entraînés | dont refusés | Temps total d'entraînement |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Fixe | 4 432 sur 5 927 | 74,78 % | 63,31 % | 0,6391 | 0 | 0 | 0 s |
| Hebdomadaire | 4 443 sur 5 927 | 74,96 % | 63,47 % | 0,6406 | 10 | 6 | 343 s (5 min 43 s) |
| Sur alerte | 4 432 sur 5 927 | 74,78 % | 63,31 % | 0,6391 | 0 | 0 | 0 s |

Chaque stratégie émet 7 000 alertes (100 par jour). Un candidat refusé compte comme un entraînement.

## Objectif SMART 3 : sur alerte comparée à l'hebdomadaire

| Cible | Règle | Cible chiffrée | Résultat | Verdict |
| --- | --- | --- | --- | --- |
| Rappel de la stratégie sur alerte | au moins 95 % du rappel hebdomadaire | au moins 71,21 % | 74,78 % (99,8 % de l'hebdomadaire) | atteint |
| Candidats entraînés par la stratégie sur alerte | au moins 50 % de candidats en moins que l'hebdomadaire | au plus 5 | 0 | atteint |

La stratégie sur alerte n'a entraîné aucun candidat : la règle de déclenchement ne s'est jamais activée, elle a donc gardé la forêt de départ pendant les 10 semaines, comme la stratégie fixe.

## Reproduire le tableau depuis les artefacts

Sur un poste neuf (après avoir installé les dépendances et le paquet avec `pip install -r requirements-freeze.txt` puis `pip install -e . --no-deps`), on peut recalculer le tableau comparatif sans relancer les entraînements. On récupère les trois dossiers `fixed/`, `weekly/` et `alert/` depuis le bucket, le dossier `archive/` contenant quant à lui le manifeste, la configuration et le modèle de départ.

```bash
mkdir -p results/final-replay
gcloud storage cp -r \
  gs://mlops-baftiju-bucket/fraud-mlops/final-replay/comparison/final-comparison-49097662762-1/fixed \
  gs://mlops-baftiju-bucket/fraud-mlops/final-replay/comparison/final-comparison-49097662762-1/weekly \
  gs://mlops-baftiju-bucket/fraud-mlops/final-replay/comparison/final-comparison-49097662762-1/alert \
  results/final-replay/
python -m fraud_detection.final_replay --compare results/final-replay/
```
