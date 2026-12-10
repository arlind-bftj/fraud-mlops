FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    FRAUD_MODEL_PATH=/app/models/baseline.joblib \
    BENTOML_DO_NOT_TRACK=true

WORKDIR /app

# dependances strictement necessaires pour servir le modele avec les memes versions qu'en local
RUN pip install --no-cache-dir \
    bentoml==1.4.40 \
    joblib==1.6.0 \
    numpy==2.3.5 \
    pandas==2.3.3 \
    scikit-learn==1.8.0 \
    scipy==1.18.1 \
    threadpoolctl==3.8.0

COPY pyproject.toml ./
COPY src ./src
RUN pip install --no-cache-dir --no-deps .

COPY models/baseline.joblib ./models/baseline.joblib

EXPOSE 8080

# exec permet a bentoml de recevoir directement les signaux d'arret du conteneur
CMD ["sh", "-c", "exec bentoml serve fraud_detection.service:FraudScoringService --host 0.0.0.0 --port ${PORT:-8080}"]
