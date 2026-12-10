import os
from typing import Any

import bentoml
from bentoml.exceptions import InvalidArgument

from fraud_detection.scoring import DEFAULT_MODEL_PATH, ScoringInputError, get_scorer


@bentoml.service(name="fraud_scoring_service")
class FraudScoringService:
    def __init__(self):
        # on charge le modele une seule fois au demarrage du service
        model_path = os.environ.get("FRAUD_MODEL_PATH", str(DEFAULT_MODEL_PATH))
        self.scorer = get_scorer(model_path)

    @bentoml.api(route="/score")
    def score(self, features: dict[str, Any]) -> dict[str, Any]:
        try:
            return self.scorer.score(features)
        except ScoringInputError as exc:
            raise InvalidArgument(str(exc)) from exc
