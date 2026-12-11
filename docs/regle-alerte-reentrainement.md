# Règle d'alerte pour le réentraînement sur baisse de rappel

Ce document fixe la règle chiffrée du ticket #25 pour la stratégie sur alerte (#26). Elle a été vérifiée uniquement sur les données de validation et de développement, sans ouvrir la période finale des 10 semaines.

## Rappel de référence de la forêt retenue

Nous utilisons la forêt aléatoire retenue à la baseline (`models/baseline.joblib`, version SHA-256 `cd962613661d0c86b77489a60a3b99674048b3b8885d8d91989214de25cecacd`). Sur le jeu de validation (`data/prepared/validation.pkl`, du 5 au 11 juin 2018, soit 7 jours et 67 042 paiements), on fixe le budget à 100 alertes par jour :

- Fraudes présentes : 557
- Alertes émises : 700
- Fraudes détectées : 423
- Recall@100 de référence : 75,94 % (`0,7594`)
- Precision@100 sur validation : 60,43 % (`0,6043`)

Sur la période de vérification du développement (du 3 au 16 juillet 2018, soit 14 jours), le rappel glissant sur 7 jours varie entre 73,11 % et 75,89 %. L'écart maximal par rapport à la référence reste à 2,83 points, donc aucune alerte ne se déclenche à tort sur cette période stable.

## Règle chiffrée retenue

À chaque date de décision du rejeu, on récupère le tableau journalier produit par `confirmed_report` (`src/fraud_detection/confirmed.py`). On regarde uniquement les 7 derniers jours entièrement confirmés et on calcule le rappel global de cette fenêtre en divisant la somme des fraudes détectées par la somme des fraudes confirmées sur ces 7 jours.

Une alerte de réentraînement est déclenchée si et seulement si les trois conditions suivantes sont réunies :

1. Délai après le dernier réentraînement (cooldown) : au moins 7 jours entièrement confirmés sont disponibles depuis la date du dernier réentraînement (`day >= last_retrain_date`).
2. Fenêtre complète : au moins 7 jours confirmés sont disponibles au total pour former la fenêtre glissante.
3. Rappel calculable et en baisse nette : la fenêtre contient au moins une fraude confirmée (`window_frauds > 0`) et l'écart `reference_recall - recall_7d` est strictement supérieur à 5 points (`0,05`).

Pour la forêt initiale (référence à 75,94 %), le système déclenche donc lorsque le rappel sur 7 jours passe strictement sous 70,94 %.

## Exemples de décision

En prenant une référence de 75 % comme dans le ticket #25 :

- Rappel sur 7 jours de 69 % (`0,75 - 0,69 = 0,06 > 0,05`) : baisse de 6 points, la règle déclenche un réentraînement (`should_retrain = True`, raison `recall_drop`).
- Rappel sur 7 jours de 72 % (`0,75 - 0,72 = 0,03 <= 0,05`) : baisse de 3 points, on attend sans réentraîner (`should_retrain = False`, raison `within_threshold`).
- Cas limite à 70 % pile (`0,75 - 0,70 = 0,05`) : la baisse n'est pas strictement supérieure à 5 points, donc on attend (`should_retrain = False`, raison `within_threshold`).

## Cas où le rappel n'est pas calculable

Il arrive qu'on ne puisse pas évaluer la règle proprement :

- Moins de 7 jours entièrement confirmés disponibles (`insufficient_confirmed_days`) : on ne déclenche rien, on attend que 7 jours complets soient confirmés et on garde le modèle actif.
- Zéro fraude confirmée sur les 7 jours de la fenêtre (`no_fraud_in_window`, `recall_7d = None`) : le rappel est indéfini car on ne peut pas diviser par zéro. Dans ce cas aussi, on attend et on conserve le modèle actif.

## Délai avant une nouvelle alerte (cooldown)

Après chaque tentative de réentraînement à une date `last_retrain_date` (que le candidat ait été accepté ou refusé), le système attend d'avoir 7 jours entièrement confirmés à partir de cette date (`day >= last_retrain_date`, raison `cooldown_active`) avant de pouvoir redéclencher.

Avec le délai de confirmation des labels de 7 jours, cela garantit deux choses. Premièrement, on évite de relancer des entraînements tous les jours sur la même baisse tant que les nouveaux labels ne sont pas arrivés. Deuxièmement, la décision suivante porte uniquement sur des journées confirmées qui suivent le dernier réentraînement, ce qui évite de réagir deux fois au même épisode passé. Si la baisse persiste une fois ces 7 nouveaux jours confirmés disponibles, la règle redéclenche normalement.

## Interface prête pour le ticket #26

La logique pure est implémentée dans `src/fraud_detection/retrain_trigger.py` avec deux fonctions prêtes à être appelées dans la boucle du rejeu (#26) :

- `compute_reference_recall(...)` calcule le Recall@100 de référence du modèle initial sur `data/prepared/validation.pkl`.
- `evaluate_retrain_trigger(reference_recall, confirmed_daily, last_retrain_date=None, last_retrain_id=None, ...)` renvoie un dictionnaire contenant la décision (`should_retrain`), le motif (`reason` parmi `recall_drop`, `within_threshold`, `cooldown_active`, `insufficient_confirmed_days`, `no_fraud_in_window`), les valeurs observées (`reference_recall`, `recall_7d`, `recall_drop`) et les bornes de la fenêtre (`window_start`, `window_end`, `window_frauds`, `window_detected_frauds`).
