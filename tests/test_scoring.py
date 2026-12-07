import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

from fraud_detection.scoring import (
    FraudScorer,
    InvalidFeatureValueError,
    MissingFeaturesError,
    ScoringInputError,
    _cached_scorer,
    get_scorer,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = REPO_ROOT / "models" / "baseline.joblib"
ORACLE_REQUEST_PATH = REPO_ROOT / "tests" / "data" / "payment_892157_request.json"
ORACLE_EXPECTED_PATH = REPO_ROOT / "tests" / "data" / "payment_892157_expected.json"


class _InvertedClassesModel:
    """Minimal picklable estimator with classes_ = [1, 0] to verify class index lookup."""

    classes_ = np.array([1, 0])

    def predict_proba(self, frame: pd.DataFrame) -> np.ndarray:
        return np.array([[0.82, 0.18]] * len(frame), dtype=float)


class FraudScorerUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmpdir.name)
        self.feature_names = ["feat_a", "feat_b", "feat_c"]
        train_x = pd.DataFrame(
            [
                [0.0, 1.0, 2.0],
                [1.0, 0.0, 0.5],
                [5.0, 4.0, 3.0],
                [6.0, 5.0, 4.0],
            ],
            columns=self.feature_names,
        )
        train_y = np.array([0, 0, 1, 1])
        model = LogisticRegression(random_state=0)
        model.fit(train_x, train_y)

        self.model_file = self.tmp_path / "synthetic.joblib"
        joblib.dump({"model": model, "features": self.feature_names, "selected_model": "logreg"}, self.model_file)
        self.expected_sha256 = hashlib.sha256(self.model_file.read_bytes()).hexdigest()

    def tearDown(self) -> None:
        _cached_scorer.cache_clear()
        self._tmpdir.cleanup()

    def test_loads_model_once_and_computes_sha256_version(self) -> None:
        with patch("fraud_detection.scoring.joblib.load", wraps=joblib.load) as mock_load:
            scorer = FraudScorer(self.model_file)
            first = scorer.score({"feat_a": 1.0, "feat_b": 2.0, "feat_c": 3.0})
            second = scorer.score({"feat_a": 4.0, "feat_b": 5.0, "feat_c": 6.0})

        self.assertEqual(mock_load.call_count, 1)
        self.assertEqual(first["model_version"], self.expected_sha256)
        self.assertEqual(second["model_version"], self.expected_sha256)
        self.assertIsInstance(first["score"], float)
        self.assertGreaterEqual(first["score"], 0.0)
        self.assertLessEqual(first["score"], 1.0)

    def test_get_scorer_caches_by_resolved_path(self) -> None:
        _cached_scorer.cache_clear()
        with patch("fraud_detection.scoring.joblib.load", wraps=joblib.load) as mock_load:
            scorer_one = get_scorer(self.model_file)
            scorer_two = get_scorer(str(self.model_file))

        self.assertIs(scorer_one, scorer_two)
        self.assertEqual(mock_load.call_count, 1)

    def test_feature_key_order_invariance_and_extra_keys(self) -> None:
        scorer = FraudScorer(self.model_file)
        ordered = {"feat_a": 2.5, "feat_b": 1.0, "feat_c": 0.25}
        reversed_with_extra = {"extra_ignored": 999, "feat_c": 0.25, "feat_b": 1.0, "feat_a": 2.5}

        res_ordered = scorer.score(ordered)
        res_reversed = scorer.score(reversed_with_extra)

        self.assertEqual(res_ordered["score"], res_reversed["score"])
        self.assertEqual(res_ordered["model_version"], self.expected_sha256)

    def test_uses_fraud_class_index_from_classes_attribute(self) -> None:
        inverted_file = self.tmp_path / "inverted.joblib"
        joblib.dump({"model": _InvertedClassesModel(), "features": ["x"]}, inverted_file)
        scorer = FraudScorer(inverted_file)
        result = scorer.score({"x": 1.0})
        self.assertAlmostEqual(result["score"], 0.82)

    def test_score_payload_valid_and_invalid(self) -> None:
        scorer = FraudScorer(self.model_file)
        payload = {"features": {"feat_a": 1, "feat_b": 2, "feat_c": 3}}
        result = scorer.score_payload(payload)
        self.assertEqual(result["model_version"], self.expected_sha256)
        self.assertIsInstance(result["score"], float)

        with self.assertRaises(ScoringInputError):
            scorer.score_payload(["not", "a", "mapping"])  # type: ignore[arg-type]

        with self.assertRaises(MissingFeaturesError) as ctx:
            scorer.score_payload({})
        self.assertIn("features", str(ctx.exception))

    def test_rejects_non_mapping_features(self) -> None:
        scorer = FraudScorer(self.model_file)
        for bad_input in (None, [1.0, 2.0, 3.0], "feat_a=1", 42):
            with self.subTest(bad_input=bad_input), self.assertRaises(ScoringInputError):
                scorer.score(bad_input)  # type: ignore[arg-type]

    def test_rejects_missing_features_with_explicit_names(self) -> None:
        scorer = FraudScorer(self.model_file)
        with self.assertRaises(MissingFeaturesError) as ctx:
            scorer.score({"feat_b": 1.0})

        self.assertIsInstance(ctx.exception, ValueError)
        self.assertEqual(ctx.exception.missing_features, ("feat_a", "feat_c"))
        self.assertIn("feat_a", str(ctx.exception))
        self.assertIn("feat_c", str(ctx.exception))

    def test_rejects_non_numeric_boolean_and_non_finite_values(self) -> None:
        scorer = FraudScorer(self.model_file)
        bad_values = [
            "1.0",
            None,
            [1.0],
            {"nested": 1.0},
            True,
            False,
            np.bool_(True),
            float("nan"),
            np.nan,
            float("inf"),
            float("-inf"),
            10**400,
        ]
        for bad_val in bad_values:
            with self.subTest(bad_val=repr(bad_val)), self.assertRaises(InvalidFeatureValueError) as ctx:
                scorer.score({"feat_a": bad_val, "feat_b": 1.0, "feat_c": 2.0})
            self.assertIsInstance(ctx.exception, ValueError)
            self.assertIn("feat_a", str(ctx.exception))


@unittest.skipUnless(MODEL_PATH.exists(), "models/baseline.joblib not present (e.g. CI without dvc pull)")
class FraudScorerOracleIntegrationTests(unittest.TestCase):
    def test_oracle_payment_892157(self) -> None:
        request_payload = json.loads(ORACLE_REQUEST_PATH.read_text(encoding="utf-8"))
        expected = json.loads(ORACLE_EXPECTED_PATH.read_text(encoding="utf-8"))

        expected_model_version = hashlib.sha256(MODEL_PATH.read_bytes()).hexdigest()

        scorer = FraudScorer(MODEL_PATH)
        result = scorer.score_payload(request_payload)

        self.assertRegex(result["model_version"], r"^[0-9a-f]{64}$")
        self.assertEqual(result["model_version"], expected_model_version)
        self.assertAlmostEqual(result["score"], expected["expected_score"], delta=1e-6)

        reversed_features = dict(reversed(list(request_payload["features"].items())))
        reversed_result = scorer.score(reversed_features)
        self.assertAlmostEqual(reversed_result["score"], result["score"], delta=1e-12)
        self.assertEqual(reversed_result["model_version"], expected_model_version)
        self.assertEqual(result["model_version"], expected["model_version"])


if __name__ == "__main__":
    unittest.main()
