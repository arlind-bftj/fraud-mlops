# Déploiement de l'API sur Cloud Run

Cette page regroupe les informations du service Cloud Run mis en place pour le ticket #11. Elle permet de retrouver exactement quelle image et quelle version du modèle tournent dans le cloud, de verifier le résultat du test de référence et de revenir rapidement à une version précédente si besoin.

## Informations du service déployé

Le service est déployé sur Cloud Run dans le projet `mlops-baftiju-project`, région `europe-west6`, à partir de l'image publiée dans Artifact Registry lors du ticket #10.

- Service Cloud Run : `fraud-api`
- URL du service : `https://fraud-api-su735engbq-oa.a.run.app`
- Révision active : `fraud-api-00001-pcv`
- Image déployée (avec digest) : `europe-west6-docker.pkg.dev/mlops-baftiju-project/fraud-api/fraud-api@sha256:28c960e69177aab94814da7809b95fa898cea77772ff30864772e6287c37b509`

On utilise la référence avec digest (`@sha256:...`) plutôt qu'un simple tag pour être certain de déployer exactement la même image que celle construite et testée en intégration continue.

## Vérification de l'API et comparaison avec #8

Pour tester le service déployé, on appelle la route `POST /score` avec un compte autorisé en envoyant la requête d'exemple `payment_892157_request.json` issue du ticket #5 (paiement `892157` du 3 juillet 2018). Le jeton d'identité est généré à la volée via `gcloud`, sans rien stocker dans le dépôt.

```bash
curl -s -X POST "https://fraud-api-su735engbq-oa.a.run.app/score" \
  -H "Authorization: Bearer $(gcloud auth print-identity-token)" \
  -H "Content-Type: application/json" \
  -d @payment_892157_request.json
```

Réponse obtenue sur Cloud Run :

```json
{"score": 0.15803143677977066, "model_version": "cd962613661d0c86b77489a60a3b99674048b3b8885d8d91989214de25cecacd"}
```

Comparaison avec le test conteneurisé de #8 :

- Le score retourné par Cloud Run (`0.15803143677977066`) est identique à celui obtenu en local dans le conteneur Docker de #8 et correspond au score de référence de #5 (`0.15803144`, largement dans la tolérance fixée à `1e-6`).
- Le champ `model_version` (`cd962613661d0c86b77489a60a3b99674048b3b8885d8d91989214de25cecacd`) correspond exactement à l'empreinte SHA-256 du fichier modèle embarqué dans l'image de #8.

On peut donc relier directement chaque réponse de l'API à la révision Cloud Run, à l'image Artifact Registry et au fichier modèle exact qui a produit le score.

## Procédure pour revenir à une révision précédente

Dès qu'une seconde révision existe sur Cloud Run, on peut revenir à une révision précédente sans reconstruire d'image en redirigeant tout le trafic vers la révision voulue.

1. Lister les révisions existantes du service pour identifier le nom exact de la révision à restaurer :

```bash
gcloud run revisions list \
  --service=fraud-api \
  --region=europe-west6 \
  --project=mlops-baftiju-project
```

2. Basculer 100 % du trafic vers la révision choisie (en remplaçant `<REVISION>` par exemple par `fraud-api-00001-pcv`) :

```bash
gcloud run services update-traffic fraud-api \
  --region=europe-west6 \
  --project=mlops-baftiju-project \
  --to-revisions=<REVISION>=100
```

3. Vérifier ensuite que le trafic pointe bien sur la bonne révision et relancer l'appel `POST /score` sur `payment_892157_request.json` pour confirmer que le champ `model_version` renvoyé correspond à la version attendue.

## Bilan du benchmark sur 1 000 requêtes (ticket #12)

Pour mesurer les performances réelles de l'API dans le cloud, nous avons exécuté le script de benchmark `scripts/benchmark_api.py` le 2026-12-10 (heure UTC) sur la révision `fraud-api-00001-pcv` déployée dans la région `europe-west6`.

Commande exacte utilisée (le jeton d'authentification est placé dans une variable d'environnement à la volée sans rien stocker en dur, et la sortie texte du script est copiée dans un fichier via `tee`) :

```bash
export API_AUTH_TOKEN="$(gcloud auth print-identity-token)"
python scripts/benchmark_api.py \
  --url https://fraud-api-su735engbq-oa.a.run.app/score \
  --mode smart \
  --auth-env API_AUTH_TOKEN \
  --output-json results/api/cloud_run_benchmark.json \
  | tee results/api/cloud_run_benchmark.txt
```

Les résultats complets sont enregistrés dans `results/api/cloud_run_benchmark.json` et `results/api/cloud_run_benchmark.txt` :

- Appel à froid (mesuré séparément) : `377.24 ms` (statut HTTP `200`)
- Appels de chauffe exclus de la mesure : 50 requêtes
- Appels mesurés : 1 000 requêtes à 1 req/s (999 réussies, 1 échec)
- Latence p95 sur les appels mesurés valides : `259.60 ms`
- Erreurs mesurées : 1 timeout (`0.10 %`), aucune erreur HTTP, aucune réponse invalide et aucune erreur réseau

Verdict par rapport aux objectifs SMART :

- Latence p95 inférieure à 500 ms : PASS (`259.60 ms < 500 ms`)
- Taux d'erreurs inférieur à 1 % : PASS (`0.10 % < 1 %`)

Les appels correspondants ont été vérifiés dans les journaux Cloud Run sur la révision `fraud-api-00001-pcv`. Un extrait des logs avec les codes HTTP `200` et les temps de réponse est conservé dans `results/api/cloud_run_logs_sample.txt`.
