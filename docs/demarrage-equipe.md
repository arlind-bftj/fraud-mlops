# Démarrage de l'équipe

## Issues à créer

| Titre | Critères de fin |
| --- | --- |
| Explorer le simulateur | Import reproductible, schéma, fraudes par jour, provenance et licence documentés |
| Valider le protocole temporel | Périodes, délai, K et variables définis dans la documentation et la configuration |
| Construire la baseline | Préparation, entraînement, métriques et pipeline DVC sur le protocole validé |
| Déployer et observer la baseline | API testée, version du modèle, logs persistants et mesure de latence |

Attribuer chaque issue à un responsable et désigner un relecteur.
La baseline dépend des deux premières tâches. Le déploiement dépend d'un modèle
évalué. Les membres peuvent préparer les contrats et tests en parallèle.

## Réglages GitHub

Vérifier que les quatre membres ont accepté l'invitation. Si le forfait le
permet, protéger `main` : PR, une approbation, discussions résolues, pas de
force push ni suppression. Après un premier passage de la CI, exiger le check
`Python checks`. Ne pas fusionner automatiquement la PR d'initialisation.

Les issues et protections décrites ici restent à configurer dans GitHub.
Aucun secret cloud n'est nécessaire à la CI initiale.
