import hashlib
import math
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

DEFAULT_MODEL_PATH = Path("models/baseline.joblib")


class ScoringInputError(ValueError):
    pass


class MissingFeaturesError(ScoringInputError):
    def __init__(self, missing_features, message=None):
        self.missing_features = tuple(missing_features)
        if message is None:
            message = f"Missing required features: {', '.join(self.missing_features)}"
        super().__init__(message)


class InvalidFeatureValueError(ScoringInputError):
    def __init__(self, feature_name, reason):
        self.feature_name = feature_name
        self.reason = reason
        super().__init__(f"Invalid value for feature '{feature_name}': {reason}")


def compute_file_sha256(file_path):
    digest = hashlib.sha256()
    with Path(file_path).open("rb") as handle:
        # on lit par blocs pour eviter de charger un gros modele en memoire
        chunk = handle.read(65536)
        while chunk:
            digest.update(chunk)
            chunk = handle.read(65536)
    return digest.hexdigest()


def _validate_feature_value(name, value):
    # en python bool herite de int donc on le filtre en premier
    if isinstance(value, (bool, np.bool_)):
        raise InvalidFeatureValueError(name, "boolean values are not allowed")
    if not isinstance(value, (int, float, np.integer, np.floating)):
        raise InvalidFeatureValueError(name, f"expected a numeric value, got {type(value).__name__}")

    try:
        numeric = float(value)
    except OverflowError as exc:
        raise InvalidFeatureValueError(name, "value overflows float64 range") from exc

    if not math.isfinite(numeric):
        raise InvalidFeatureValueError(name, "value must be finite (not NaN or infinity)")
    return numeric


class FraudScorer:
    def __init__(self, model_path=DEFAULT_MODEL_PATH):
        self.model_path = Path(model_path)
        self.model_version = compute_file_sha256(self.model_path)

        artifact = joblib.load(self.model_path)
        if not isinstance(artifact, dict) or "model" not in artifact or "features" not in artifact:
            raise ValueError(f"Invalid model artifact at '{self.model_path}': expected mapping with 'model' and 'features' keys")

        features = list(artifact["features"])
        if not features:
            raise ValueError(f"Invalid model artifact at '{self.model_path}': 'features' must not be empty")

        self.model = artifact["model"]
        self.features = tuple(features)

        classes = list(getattr(self.model, "classes_", []))
        self._fraud_class_index = classes.index(1) if 1 in classes else 1

    def score(self, features):
        if not isinstance(features, dict):
            raise ScoringInputError(f"Expected 'features' to be a mapping, got {type(features).__name__}")

        missing = [name for name in self.features if name not in features]
        if missing:
            raise MissingFeaturesError(missing)

        ordered_row = {name: _validate_feature_value(name, features[name]) for name in self.features}
        frame = pd.DataFrame([ordered_row], columns=list(self.features))
        probabilities = self.model.predict_proba(frame)
        fraud_score = float(probabilities[0, self._fraud_class_index])

        return {"score": fraud_score, "model_version": self.model_version}

    def score_payload(self, payload):
        if not isinstance(payload, dict):
            raise ScoringInputError(f"Expected payload to be a mapping, got {type(payload).__name__}")
        if "features" not in payload:
            raise MissingFeaturesError(["features"], "Missing required key 'features' in payload")
        return self.score(payload["features"])


@lru_cache(maxsize=8)
def _cached_scorer(resolved_path):
    return FraudScorer(model_path=resolved_path)


def get_scorer(model_path=DEFAULT_MODEL_PATH):
    return _cached_scorer(Path(model_path).resolve())


def score_features(features, model_path=DEFAULT_MODEL_PATH):
    return get_scorer(model_path).score(features)
