# Notre protocole

Ces choix sont un premier brouillon à valider ensemble.

1. On sépare entraînement, validation et test dans l’ordre du temps. La normalisation est ajustée uniquement sur l’entraînement.
2. On calcule les historiques avec le passé. On prévoit assez de données avant la période évaluée pour construire ces historiques.
3. On révèle les labels après un délai simulé de sept jours. C’est notre hypothèse initiale, pas une règle bancaire universelle.
4. On compare les stratégies sur les mêmes transactions avec les mêmes labels disponibles et le même budget K.
5. On choisit les seuils et les règles de remplacement sur la validation. On fixe la méthode avant le rejeu final. Pendant ce rejeu, seuls les labels devenus disponibles peuvent servir aux mises à jour.
6. On teste un scénario sans changement puis un changement contrôlé. On mesure l’effet réel et on répète avec plusieurs graines.

On doit encore choisir les dates, K, le volume, la fenêtre d’apprentissage et le détecteur de dérive. Ces valeurs vont dans `params.yaml`.

Une prédiction garde l’identifiant de transaction, la date, le score et la version du modèle. Les labels sont séparés avec leur date de disponibilité. Les journaux sont aussi séparés par expérience.
