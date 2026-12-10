import json
from pathlib import Path
import tempfile
import unittest

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier

from fraud_detection.score_monitoring import daily_scores, describe_scores, run_monitoring
from fraud_detection.scoring import FraudScorer


class DescribeScoresTests(unittest.TestCase):
    def test_median_and_central_range(self):
        summary = describe_scores([0.0, 0.1, 0.2, 0.3, 0.4])
        self.assertAlmostEqual(summary["median"], 0.2)
        self.assertAlmostEqual(summary["q25"], 0.1)
        self.assertAlmostEqual(summary["q75"], 0.3)
        self.assertEqual(summary["payments"], 5)

    def test_empty_scores_are_rejected(self):
        with self.assertRaises(ValueError):
            describe_scores([])

    def test_daily_scores_keep_each_day_and_model_version(self):
        log = pd.DataFrame({
            "TRANSACTION_ID": [1, 2, 3, 4],
            "TX_DATETIME": ["2018-07-03T08:00:00Z", "2018-07-03T20:00:00Z", "2018-07-04T09:00:00Z", "2018-07-04T10:00:00Z"],
            "score": [0.1, 0.3, 0.5, 0.7],
            "model_version": ["abc", "abc", "abc", "def"],
        })
        daily = daily_scores(log)
        self.assertEqual(daily["day"].dt.strftime("%Y-%m-%d").tolist(), ["2018-07-03", "2018-07-04"])
        self.assertEqual(daily["median"].tolist(), [0.2, 0.6])
        self.assertEqual(daily["payments"].tolist(), [2, 2])
        self.assertEqual(daily["model_version"].tolist(), ["abc", "abc,def"])


class RunMonitoringTests(unittest.TestCase):
    def test_figure_and_reference_from_validation_scores(self):
        rng = np.random.default_rng(0)
        columns = ["TX_AMOUNT", "customer_count_7d"]
        validation = pd.DataFrame({
            "TX_DATETIME": pd.date_range("2018-06-05", periods=300, freq="30min", tz="UTC"),
            "TX_AMOUNT": rng.gamma(2, 30, 300),
            "customer_count_7d": rng.integers(0, 10, 300),
            "TX_FRAUD": rng.integers(0, 2, 300),
        })
        model = RandomForestClassifier(n_estimators=5, max_depth=3, random_state=0).fit(validation[columns], validation["TX_FRAUD"])

        with tempfile.TemporaryDirectory() as tmpdir:
            model_path = Path(tmpdir) / "model.joblib"
            joblib.dump({"model": model, "features": columns}, model_path)
            validation_path = Path(tmpdir) / "validation.pkl"
            validation.to_pickle(validation_path)
            version = FraudScorer(model_path).model_version
            log_path = Path(tmpdir) / "scores.csv"
            pd.DataFrame({
                "TRANSACTION_ID": range(6),
                "TX_DATETIME": ["2018-07-03T08:00:00Z"] * 3 + ["2018-07-04T08:00:00Z"] * 3,
                "score": [0.1, 0.2, 0.3, 0.9, 0.9, 0.9],
                "model_version": [version] * 6,
            }).to_csv(log_path, index=False)

            reference, daily, files = run_monitoring(log_path, tmpdir, model_path=model_path, validation_path=validation_path)

            expected = model.predict_proba(validation[columns])[:, 1]
            self.assertAlmostEqual(reference["median"], float(np.median(expected)))
            self.assertEqual(reference["payments"], 300)
            self.assertEqual(reference["period_start"], "2018-06-05")
            self.assertEqual(reference["model_version"], version)
            self.assertEqual(len(daily), 2)
            for path in files:
                self.assertTrue(Path(path).exists(), path)
            saved = json.loads(Path(files[-1]).read_text())
            self.assertIn("2018-07-04", saved["days_with_median_outside_reference"])


if __name__ == "__main__":
    unittest.main()
