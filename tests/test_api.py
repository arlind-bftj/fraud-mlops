import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import joblib
import numpy as np
import pandas as pd
from bentoml._internal.configuration.containers import BentoMLContainer
from prometheus_client import CollectorRegistry
from sklearn.linear_model import LogisticRegression
from starlette.testclient import TestClient

from fraud_detection.scoring import _cached_scorer
from fraud_detection.service import FraudScoringService

REPO_ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = REPO_ROOT / "models" / "baseline.joblib"
ORACLE_REQUEST_PATH = REPO_ROOT / "tests" / "data" / "payment_892157_request.json"
ORACLE_EXPECTED_PATH = REPO_ROOT / "tests" / "data" / "payment_892157_expected.json"


def _make_client():
    # bentoml enregistre ses metriques prometheus globalement a chaque to_asgi()
    metrics_client = BentoMLContainer.metrics_client.get()
    metrics_client._pid = os.getpid()
    metrics_client._registry = CollectorRegistry()
    return TestClient(FraudScoringService.to_asgi())


class FraudApiUnitTests(unittest.TestCase):
    def setUp(self):
        _cached_scorer.cache_clear()
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmpdir.name)
        self.feature_names = ["feat_a", "feat_b", "feat_c"]

        train_x = pd.DataFrame([[0.0, 1.0, 2.0], [1.0, 0.0, 0.5], [5.0, 4.0, 3.0], [6.0, 5.0, 4.0]], columns=self.feature_names)
        train_y = np.array([0, 0, 1, 1])
        model = LogisticRegression(random_state=0)
        model.fit(train_x, train_y)

        self.model_file = self.tmp_path / "synthetic.joblib"
        joblib.dump({"model": model, "features": self.feature_names}, self.model_file)
        self.expected_sha256 = hashlib.sha256(self.model_file.read_bytes()).hexdigest()

    def tearDown(self):
        _cached_scorer.cache_clear()
        self._tmpdir.cleanup()

    def test_score_valid_request_and_loads_model_once(self):
        with patch.dict(os.environ, {"FRAUD_MODEL_PATH": str(self.model_file)}), patch("fraud_detection.scoring.joblib.load", wraps=joblib.load) as mock_load:
            with _make_client() as client:
                first = client.post("/score", json={"features": {"feat_a": 1.0, "feat_b": 2.0, "feat_c": 3.0}})
                second = client.post("/score", json={"features": {"feat_c": 3.0, "feat_b": 2.0, "feat_a": 1.0}})

        self.assertEqual(mock_load.call_count, 1)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)

        body_first = first.json()
        body_second = second.json()
        self.assertEqual(body_first["model_version"], self.expected_sha256)
        self.assertEqual(body_second["model_version"], self.expected_sha256)
        self.assertIsInstance(body_first["score"], float)
        self.assertGreaterEqual(body_first["score"], 0.0)
        self.assertLessEqual(body_first["score"], 1.0)
        self.assertAlmostEqual(body_first["score"], body_second["score"], delta=1e-12)

    def test_missing_feature_returns_explicit_4xx(self):
        with patch.dict(os.environ, {"FRAUD_MODEL_PATH": str(self.model_file)}):
            with _make_client() as client:
                response = client.post("/score", json={"features": {"feat_a": 1.0, "feat_b": 2.0}})

        self.assertIn(response.status_code, (400, 422))
        self.assertIn("feat_c", response.text)

    def test_non_numeric_and_boolean_values_return_explicit_4xx(self):
        bad_values = ["1.0", "abc", None, [1.0], True, False]

        with patch.dict(os.environ, {"FRAUD_MODEL_PATH": str(self.model_file)}):
            with _make_client() as client:
                for bad_value in bad_values:
                    with self.subTest(bad_value=repr(bad_value)):
                        response = client.post("/score", json={"features": {"feat_a": bad_value, "feat_b": 1.0, "feat_c": 2.0}})
                        self.assertIn(response.status_code, (400, 422))
                        self.assertIn("feat_a", response.text)

    def test_nan_and_infinity_return_explicit_4xx(self):
        raw_nan = b'{"features": {"feat_a": NaN, "feat_b": 1.0, "feat_c": 2.0}}'
        raw_inf = b'{"features": {"feat_a": Infinity, "feat_b": 1.0, "feat_c": 2.0}}'
        headers = {"Content-Type": "application/json"}

        with patch.dict(os.environ, {"FRAUD_MODEL_PATH": str(self.model_file)}):
            with _make_client() as client:
                resp_nan = client.post("/score", content=raw_nan, headers=headers)
                resp_inf = client.post("/score", content=raw_inf, headers=headers)
                resp_str_nan = client.post("/score", json={"features": {"feat_a": "NaN", "feat_b": 1.0, "feat_c": 2.0}})

        for response in (resp_nan, resp_inf, resp_str_nan):
            self.assertIn(response.status_code, (400, 422))
            self.assertTrue(response.text.strip())

    def test_malformed_payloads_return_4xx(self):
        malformed_json_payloads = [{}, {"features": None}, {"features": [1.0, 2.0, 3.0]}, []]

        with patch.dict(os.environ, {"FRAUD_MODEL_PATH": str(self.model_file)}):
            with _make_client() as client:
                for payload in malformed_json_payloads:
                    with self.subTest(payload=repr(payload)):
                        response = client.post("/score", json=payload)
                        self.assertIn(response.status_code, (400, 422))

                invalid_json = client.post("/score", content=b"{not-json", headers={"Content-Type": "application/json"})
                self.assertIn(invalid_json.status_code, (400, 422))


@unittest.skipUnless(MODEL_PATH.exists(), "models/baseline.joblib not present (e.g. CI without dvc pull)")
class FraudApiOracleIntegrationTests(unittest.TestCase):
    def setUp(self):
        _cached_scorer.cache_clear()

    def tearDown(self):
        _cached_scorer.cache_clear()

    def test_oracle_payment_892157_valid_request(self):
        request_payload = json.loads(ORACLE_REQUEST_PATH.read_text(encoding="utf-8"))
        expected = json.loads(ORACLE_EXPECTED_PATH.read_text(encoding="utf-8"))

        with patch.dict(os.environ, {"FRAUD_MODEL_PATH": str(MODEL_PATH)}):
            with _make_client() as client:
                response = client.post("/score", json=request_payload)

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["model_version"], expected["model_version"])
        self.assertAlmostEqual(body["score"], expected["expected_score"], delta=1e-6)

    def test_oracle_missing_feature_returns_4xx(self):
        request_payload = json.loads(ORACLE_REQUEST_PATH.read_text(encoding="utf-8"))
        del request_payload["features"]["TX_AMOUNT"]

        with patch.dict(os.environ, {"FRAUD_MODEL_PATH": str(MODEL_PATH)}):
            with _make_client() as client:
                response = client.post("/score", json=request_payload)

        self.assertIn(response.status_code, (400, 422))
        self.assertIn("TX_AMOUNT", response.text)

    def test_oracle_non_numeric_feature_returns_4xx(self):
        request_payload = json.loads(ORACLE_REQUEST_PATH.read_text(encoding="utf-8"))
        request_payload["features"]["TX_AMOUNT"] = "trente"

        with patch.dict(os.environ, {"FRAUD_MODEL_PATH": str(MODEL_PATH)}):
            with _make_client() as client:
                response = client.post("/score", json=request_payload)

        self.assertIn(response.status_code, (400, 422))
        self.assertIn("TX_AMOUNT", response.text)


if __name__ == "__main__":
    unittest.main()
