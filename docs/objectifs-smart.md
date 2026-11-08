# Objectifs SMART : premier brouillon

**Projet :** apprentissage continu appliqué à la détection de fraude sur des paiements par carte.

Notre objectif est de comparer un modèle fixe, un réentraînement périodique et un réentraînement déclenché par dérive. Nous voulons mesurer leur capacité à détecter les fraudes avec un budget d’alertes identique, ainsi que leur effort de calcul.

Les échéances et les seuils ci-dessous sont des propositions à discuter. Les dates exactes du séminaire et du rendu final restent à compléter. Nous ne supposons pas qu’une stratégie sera meilleure avant de l’avoir testée.

## Avant le séminaire

### 1. Disposer de données exploitables et d’un protocole clair

**Objectif :** au plus tard une semaine avant le séminaire, préparer et versionner un jeu de transactions issu du simulateur du Fraud Detection Handbook, couvrant au moins 90 jours simulés. Documenter les variables retenues, les périodes d’entraînement et de validation, le délai des labels et le budget quotidien d’alertes K.

**Preuve de réussite :** une fiche de données, un rapport sur les valeurs manquantes et le nombre de fraudes par période, ainsi qu’un découpage chronologique enregistré dans la configuration. Des vérifications confirment que les agrégations n’utilisent pas le futur et que les labels non encore disponibles ne servent pas à l’entraînement.

**Pourquoi c’est réaliste et utile :** le simulateur existe déjà et permet d’ajuster le volume. Nous conservons une durée suffisante pour préparer l’étude temporelle. Les 90 jours sont une cible de travail à confirmer après exploration.

### 2. Construire une première expérience reproductible

**Objectif :** avant le séminaire, entraîner une régression logistique et une forêt aléatoire sur le même découpage, puis sélectionner une baseline sur la validation selon le Recall@K, avec la Precision@K et l’Average Precision comme mesures complémentaires.

**Preuve de réussite :** une commande lance la préparation, l’entraînement et l’évaluation. Le rapport contient les trois métriques, les effectifs de fraude et le temps d’entraînement des deux modèles. Les versions des données, du code, des dépendances et les graines aléatoires sont enregistrées. Un second membre du groupe reproduit l’expérience, avec des écarts de métriques inférieurs à 0,001 en valeur absolue dans l’environnement défini.

**Pourquoi c’est réaliste et utile :** les modèles sont entraînables sur CPU et les outils du labo peuvent être réutilisés. Nous fixerons une éventuelle cible de qualité après ces premières mesures, sans inventer un rappel minimum à l’avance.

### 3. Démontrer un service cloud observable

**Objectif :** avant le séminaire, déployer la baseline dans une API cloud et réaliser un test de 100 requêtes valides séquentielles après préchauffage. Viser au moins 99 réponses réussies et une latence p95 inférieure à une seconde, mesurée depuis le client de test.

**Preuve de réussite :** une démonstration de prédiction et un rapport du test. Chaque prédiction journalise un identifiant de transaction, un horodatage, la version du modèle, le score et la durée de traitement. Un suivi affiche le nombre de requêtes, les erreurs et la latence. Le temps de démarrage à froid est relevé séparément.

**Pourquoi c’est réaliste et utile :** une API légère suffit pour démontrer le système complet. Le seuil d’une seconde est une cible pédagogique à valider selon l’hébergement, pas une exigence de paiement bancaire en temps réel.

## Entre le séminaire et le rendu final

### 4. Comparer les trois stratégies de mise à jour

**Objectif :** au plus tard une semaine avant le rendu final, comparer les trois stratégies sur un scénario témoin sans changement programmé et un scénario avec changement contrôlé, chacun répété avec trois graines de simulation. Cela représente 18 exécutions de stratégie.

**Preuve de réussite :** un tableau et des courbes comparent Recall@K, Precision@K, Average Precision, nombre de réentraînements et durée totale d’entraînement. Pour chaque scénario et graine, les stratégies reçoivent exactement les mêmes transactions et les mêmes labels disponibles. L’algorithme, les variables et la fenêtre d’apprentissage des stratégies adaptatives sont fixés avant l’évaluation finale.

**Pourquoi c’est réaliste et utile :** le rejeu accéléré permet plusieurs expériences sur CPU. Les seuils du détecteur de dérive et les règles de promotion sont choisis sur les données de développement. Les résultats peuvent montrer un gain, une absence de gain ou une dégradation.

### 5. Vérifier le remplacement des modèles

**Objectif :** avant le rendu final, automatiser la validation d’un modèle candidat avant son déploiement et démontrer le retour à la version précédente.

**Preuve de réussite :** deux tests contrôlés montrent qu’un candidat respectant les critères peut être promu et qu’un candidat les échouant est refusé. Un troisième test restaure le modèle précédent et confirme sa version via l’API. Les décisions et métriques sont enregistrées.

**Pourquoi c’est réaliste et utile :** cela évite de remplacer automatiquement un modèle dès qu’une dérive est détectée. Les critères de promotion seront définis après la baseline sur une fenêtre de validation aux labels connus, distincte de l’entraînement.

## Objectif complémentaire si le temps le permet

**Avant le rendu final**, entraîner et évaluer séparément une baseline sur le dataset réel ULB / Worldline. Fournir les métriques, la proportion de fraudes et les limites du découpage chronologique. Ce test complète l’étude de classification mais ne valide pas une adaptation sur plusieurs mois, car les données couvrent seulement deux jours.

## Décisions à prendre ensemble

| Point | Proposition ou information à compléter |
| --- | --- |
| Dates | Séminaire : … / Rendu final : … |
| Responsables | Attribuer un responsable et un relecteur à chaque objectif |
| Données | Confirmer durée, volume et nombre suffisant de fraudes par période |
| Alertes | Choisir K selon le volume et le garder identique entre stratégies |
| Labels | Tester un délai de sept jours comme hypothèse initiale |
| Réentraînement | Définir fréquence, fenêtre, détecteur et critères de promotion après exploration |
| Budget | Fixer un plafond interne selon le crédit réellement restant et suivre les dépenses chaque semaine |
| Priorités | Valider les objectifs 1 à 3 pour le séminaire, puis ajuster les objectifs 4 et 5 |

## Fondement des choix

Le protocole reprend les besoins de réalisme décrits par [Dal Pozzolo et al.](https://dalpozz.github.io/static/pdf/TNNLS_2017.pdf), l’intérêt des mesures précision-rappel présenté par [Saito et Rehmsmeier](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0118432) et les exemples du [Fraud Detection Handbook](https://fraud-detection-handbook.github.io/fraud-detection-handbook/Chapter_5_ModelValidationAndSelection/ValidationStrategies.html). Les nombres de jours, répétitions et requêtes ainsi que les seuils techniques sont nos propositions de projet, pas des recommandations chiffrées de ces articles.
