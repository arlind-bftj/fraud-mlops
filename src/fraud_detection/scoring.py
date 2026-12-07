"""Reusable fraud scoring module with strict input validation and model versioning."""

from __future__ import annotations

import hashlib
import math
import numbers
from collections.abc import Mapping, Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

DEFAULT_MODEL_PATH = Path("models/baseline.joblib")


class ScoringInputError(ValueError):
    """Base exception for invalid scoring payloads or feature values (maps to HTTP 4xx)."""


class MissingFeaturesError(ScoringInputError):
    """Raised when one or more required features are missing from the input."""

    def __init__(self, missing_features: Sequence[str], message: str | None = None) -> None:
        self.missing_features = tuple(missing_features)
        if message is None:
            joined = ", ".join(self.missing_features)
            message = f"Missing required features: {joined}"
        super().__init__(message)


class InvalidFeatureValueError(ScoringInputError):
    """Raised when a feature value is non-numeric, boolean, or non-finite."""

    def __init__(self, feature_name: str, reason: str) -> None:
        self.feature_name = feature_name
        self.reason = reason
        super().__init__(f"Invalid value for feature '{feature_name}': {reason}")


def compute_file_sha256(file_path: str | Path) -> str:
    """Compute the lowercase hexadecimal SHA-256 digest of a file."""
    path = Path(file_path)
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_feature_value(name: str, value: Any) -> float:
    """Validate that a single feature value is a finite real number (excluding booleans)."""
    if isinstance(value, (bool, np.bool_)):
        raise InvalidFeatureValueError(name, "boolean values are not allowed")
    if not isinstance(value, numbers.Real):
        raise InvalidFeatureValueError(name, f"expected a numeric value, got {type(value).__name__}")
    try:
        numeric = float(value)
    except OverflowError as exc:
        raise InvalidFeatureValueError(name, "value overflows float64 range") from exc
    if not math.isfinite(numeric):
        raise InvalidFeatureValueError(name, "value must be finite (not NaN or infinity)")
    return numeric


def _resolve_fraud_class_index(model: Any) -> int:
    """Return the column index of the fraud class (label 1) in predict_proba output."""
    classes = getattr(model, "classes_", None)
    if classes is not None:
        classes_list = list(classes)
        if 1 in classes_list:
            return classes_list.index(1)
    return 1


class FraudScorer:
    """Loads a Joblib fraud model once and scores validated feature mappings."""

    def __init__(self, model_path: str | Path = DEFAULT_MODEL_PATH) -> None:
        self.model_path = Path(model_path)
        self.model_version = compute_file_sha256(self.model_path)
        artifact = joblib.load(self.model_path)
        if not isinstance(artifact, Mapping) or "model" not in artifact or "features" not in artifact:
            raise ValueError(
                f"Invalid model artifact at '{self.model_path}': expected mapping with 'model' and 'features' keys"
            )
        features = list(artifact["features"])
        if not features:
            raise ValueError(f"Invalid model artifact at '{self.model_path}': 'features' must not be empty")
        self.model = artifact["model"]
        self.features: tuple[str, ...] = tuple(features)
        self._fraud_class_index = _resolve_fraud_class_index(self.model)

    def score(self, features: Mapping[str, Any]) -> dict[str, float | str]:
        """Validate features, reorder them to match the model, and return score + model_version."""
        if not isinstance(features, Mapping):
            raise ScoringInputError(f"Expected 'features' to be a mapping, got {type(features).__name__}")

        missing = [name for name in self.features if name not in features]
        if missing:
            raise MissingFeaturesError(missing)

        ordered_row = {name: _validate_feature_value(name, features[name]) for name in self.features}
        frame = pd.DataFrame([ordered_row], columns=list(self.features))
        probabilities = self.model.predict_proba(frame)
        fraud_score = float(probabilities[0, self._fraud_class_index])

        return {
            "score": fraud_score,
            "model_version": self.model_version,
        }

    def score_payload(self, payload: Mapping[str, Any]) -> dict[str, float | str]:
        """Validate a request payload containing a 'features' mapping and score it."""
        if not isinstance(payload, Mapping):
            raise ScoringInputError(f"Expected payload to be a mapping, got {type(payload).__name__}")
        if "features" not in payload:
            raise MissingFeaturesError(["features"], "Missing required key 'features' in payload")
        return self.score(payload["features"])


@lru_cache(maxsize=8)
def _cached_scorer(resolved_path: Path) -> FraudScorer:
    return FraudScorer(model_path=resolved_path)


def get_scorer(model_path: str | Path = DEFAULT_MODEL_PATH) -> FraudScorer:
    """Return a cached FraudScorer instance for the given model path."""
    return _cached_scorer(Path(model_path).resolve())


def score_features(
    features: Mapping[str, Any],
    model_path: str | Path = DEFAULT_MODEL_PATH,
) -> dict[str, float | str]:
    """Score a feature mapping using a cached FraudScorer."""
    return get_scorer(model_path).score(features)
