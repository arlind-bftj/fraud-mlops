import tempfile
import unittest
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from fraud_detection.baseline import build_models
from fraud_detection.metrics import evaluate


class BaselineTests(unittest.TestCase):
    def setUp(self):
        self.params = {"seed": 42, "logistic_regression": {"max_iter": 1000}, "random_forest": {"n_estimators": 5, "max_depth": 3, "min_samples_leaf": 1, "n_jobs": 1}}
        self.features = pd.DataFrame({"TX_AMOUNT": [10, 20, 30, 100, 200, 300], "customer_count_7d": [1, 2, 3, 1, 2, 3]})
        self.labels = [0, 0, 0, 1, 1, 1]

    def test_scaler_uses_training_data_only(self):
        model = build_models(self.params)["logistic_regression"]
        model.fit(self.features, self.labels)
        validation = self.features + 10000
        model.predict_proba(validation)
        np.testing.assert_allclose(model[0].mean_, self.features.mean().to_numpy())

    def test_saved_models_keep_scores_and_evaluation(self):
        data = pd.DataFrame({"TRANSACTION_ID": range(6), "TX_DATETIME": pd.date_range("2018-06-19", periods=6, freq="h", tz="UTC"), "TX_FRAUD": self.labels})
        for name, model in build_models(self.params).items():
            with self.subTest(model=name), tempfile.TemporaryDirectory() as folder:
                model.fit(self.features, self.labels)
                scores = model.predict_proba(self.features)[:, 1]
                path = Path(folder) / "baseline.joblib"
                joblib.dump({"model": model, "features": list(self.features), "params": self.params, "selected_model": name}, path)
                artifact = joblib.load(path)
                restored = artifact["model"].predict_proba(self.features[artifact["features"]])[:, 1]
                np.testing.assert_allclose(restored, scores)
                summary, _ = evaluate(data, restored, 2)
                self.assertEqual(summary["alerts"], 2)
                self.assertEqual(summary["frauds"], 3)
                self.assertTrue(np.isfinite(scores).all())
                self.assertTrue(((scores >= 0) & (scores <= 1)).all())

    def test_fixed_seed_reproduces_scores(self):
        first = build_models(self.params)
        second = build_models(self.params)
        for name in first:
            with self.subTest(model=name):
                first[name].fit(self.features, self.labels)
                second[name].fit(self.features, self.labels)
                np.testing.assert_allclose(first[name].predict_proba(self.features), second[name].predict_proba(self.features))


if __name__ == "__main__":
    unittest.main()
