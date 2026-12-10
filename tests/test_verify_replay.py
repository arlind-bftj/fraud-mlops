import json
import os
from pathlib import Path
import tempfile
import unittest

import joblib
import numpy as np
import pandas as pd
import yaml
from sklearn.ensemble import RandomForestClassifier

from fraud_detection.metrics import evaluate
from fraud_detection.prepare import make_features
from fraud_detection.train import build_feature_sets
from fraud_detection.verify_replay import compare_with_baseline, run_verification, verification_window

PARAMS = yaml.safe_load(Path("params.yaml").read_text())


def small_history(seed=3, per_day=40):
    rng = np.random.default_rng(seed)
    days = pd.date_range(PARAMS["replay"]["data_start"], "2018-07-16", tz="UTC")
    times = np.concatenate([day.value + np.sort(rng.integers(0, 86400 * 10**9, per_day)) for day in days])
    count = len(times)
    return pd.DataFrame({
        "TRANSACTION_ID": np.arange(count),
        "TX_DATETIME": pd.to_datetime(times, utc=True),
        "CUSTOMER_ID": rng.integers(0, 60, count),
        "TERMINAL_ID": rng.integers(0, 80, count),
        "TX_AMOUNT": rng.gamma(2, 30, count).round(2),
        "TX_FRAUD": (rng.random(count) < 0.05).astype(int),
    })


class VerifyReplayTests(unittest.TestCase):
    def test_window_and_last_labels(self):
        start, end, as_of = verification_window(PARAMS)
        self.assertEqual(start, pd.Timestamp("2018-07-03", tz="UTC"))
        self.assertEqual(end, pd.Timestamp("2018-07-17", tz="UTC"))
        # Les confirmations arrivent jusqu'au 23 juillet inclus
        self.assertEqual(as_of, pd.Timestamp("2018-07-24", tz="UTC"))

    def test_day_by_day_replay_matches_one_shot_evaluation(self):
        raw = small_history()
        # Comme prepare.py : les variables sont calculées une fois sur tout l'historique
        features = make_features(raw, PARAMS["history_windows_days"], PARAMS["terminal_windows_days"], PARAMS["label_delay_days"], True)
        columns = build_feature_sets(list(features.columns))["terminal_ratios"]
        train = (raw["TX_DATETIME"] >= "2018-05-01") & (raw["TX_DATETIME"] < "2018-05-29")
        model = RandomForestClassifier(n_estimators=10, max_depth=5, random_state=0).fit(features.loc[train, columns], raw.loc[train, "TX_FRAUD"])
        test = (raw["TX_DATETIME"] >= "2018-07-03") & (raw["TX_DATETIME"] < "2018-07-17")
        expected, _ = evaluate(raw.loc[test], model.predict_proba(features.loc[test, columns])[:, 1], PARAMS["top_k"])

        with tempfile.TemporaryDirectory() as tmpdir:
            model_path = Path(tmpdir) / "model.joblib"
            joblib.dump({"model": model, "features": columns}, model_path)
            metrics_path = Path(tmpdir) / "metrics.json"
            metrics_path.write_text(json.dumps({"selected_model": "forest", "test": {"forest": expected}}))
            report, files = run_verification(PARAMS, "unit", output_dir=tmpdir, model_path=model_path, metrics_path=metrics_path, raw=raw)

            self.assertTrue(report["matches_seminar"], report["checks"])
            self.assertEqual(report["summary"]["transactions"], 14 * 40)
            self.assertEqual(len(report["summary"]["confirmed_days"]), 14)
            self.assertEqual(report["run_id"], "unit")
            self.assertEqual(len(report["model_version"]), 64)
            for path in files:
                self.assertTrue(Path(path).exists(), path)
            saved = json.loads(Path(files[-1]).read_text())
            self.assertEqual(saved["model_version"], report["model_version"])

    def test_a_different_count_is_reported(self):
        summary = {"transactions": 133875, "frauds": 1220, "alerts": 1400, "detected_frauds": 911, "recall_at_k": 911 / 1220, "precision_at_k": 911 / 1400, "average_precision": 0.667}
        expected = dict(summary, detected_frauds=912, recall_at_k=912 / 1220, precision_at_k=912 / 1400)
        checks = compare_with_baseline(summary, expected)
        self.assertFalse(checks["detected_frauds"]["ok"])
        self.assertFalse(checks["recall_at_k"]["ok"])
        self.assertTrue(checks["transactions"]["ok"])


if __name__ == "__main__":
    unittest.main()
