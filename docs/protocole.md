# Protocole initial à valider

Source principale : simulateur du Fraud Detection Handbook. ULB/Worldline reste
une expérience séparée. Cible binaire : 0 légitime, 1 fraude.

Choix proposés : entraînement sur CPU, régression logistique puis forêt
aléatoire. Séparer les périodes chronologiquement. Ajuster les transformations
sur l'entraînement uniquement. Exclure labels et indicateurs de scénario des
entrées du modèle.

Le rejeu utilise le temps des transactions et révèle chaque label seulement à
`label_available_at`. Un délai de sept jours est une hypothèse initiale.
Les historiques utilisent uniquement les transactions précédentes. Prévoir une
période d'historique avant l'évaluation.

Mesures : Recall@K, Precision@K, Average Precision, latence et effort de
réentraînement. Fixer K et les dates dans `params.yaml` après exploration.
Le top K correspond à une file quotidienne de vérification. Les critères de
promotion seront choisis sur la validation avant l'évaluation finale.

Décisions restantes : volume, périodes, K, fenêtre d'entraînement, méthode et
seuils de dérive, critères de promotion, hébergement et budget. Aucun de ces
choix ne doit être optimisé sur les résultats futurs de l'expérience finale.
