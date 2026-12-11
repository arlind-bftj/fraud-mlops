import contextlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import joblib
import numpy as np
import pandas as pd
import yaml
from sklearn.ensemble import RandomForestClassifier

from fraud_detection.contracts import build_confirmations_table
from fraud_detection.retraining_data import retraining_split
from fraud_detection.scoring import FraudScorer, compute_file_sha256
from fraud_detection.train_candidate import main, train_candidate

PARAMS = yaml.safe_load(Path("params.yaml").read_text())
FEATURES = ["TX_AMOUNT", "customer_count_7d", "terminal_risk_7d"]


def feature_table(first_day="2018-07-03", last_day="2018-07-16", per_day=30, seed=0):
    rng = np.random.default_rng(seed)
    rows = []
    for day in pd.date_range(first_day, last_day, tz="UTC"):
        times = day + pd.to_timedelta(np.sort(rng.integers(0, 86400, per_day)), unit="s")
        rows.append(pd.DataFrame({
            "TRANSACTION_ID": 0,
            "TX_DATETIME": times,
            "TX_AMOUNT": rng.gamma(2, 30, per_day),
            "customer_count_7d": rng.integers(0, 10, per_day),
            "terminal_risk_7d": rng.random(per_day),
            "TX_FRAUD": (rng.random(per_day) < 0.2).astype(int),
        }))
    data = pd.concat(rows, ignore_index=True)
    data["TRANSACTION_ID"] = np.arange(len(data))
    return data


def seminar_forest(path):
    data = feature_table(seed=1)
    model = RandomForestClassifier(n_estimators=5, max_depth=3, random_state=0).fit(data[FEATURES], data["TX_FRAUD"])
    joblib.dump({"model": model, "features": FEATURES}, path)


class TrainCandidateTests(unittest.TestCase):
    def setUp(self):
        features, confirmations = build_confirmations_table(feature_table(), delay_days=7)
        self.split = retraining_split(features, confirmations, "2018-07-24T00:00:00Z", train_days=7)
        self.params = dict(PARAMS, random_forest=dict(PARAMS["random_forest"], n_estimators=10))

    def test_candidate_can_be_opened_by_the_scorer(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            entry = train_candidate(self.split, self.params, FEATURES, "dev", candidates_dir=Path(tmpdir) / "candidates", journal_path=Path(tmpdir) / "journal.jsonl")
            scorer = FraudScorer(entry["model_path"])
            self.assertEqual(scorer.features, tuple(FEATURES))
            self.assertEqual(scorer.model_version, entry["model_version"])
            result = scorer.score({name: float(self.split.validation.iloc[0][name]) for name in FEATURES})
            self.assertTrue(0.0 <= result["score"] <= 1.0)

            artifact = joblib.load(entry["model_path"])
            self.assertEqual(artifact["training"]["train_start"], "2018-07-03")
            self.assertEqual(artifact["training"]["train_end"], "2018-07-09")
            self.assertEqual(artifact["model"].get_params()["max_depth"], PARAMS["random_forest"]["max_depth"])
            self.assertEqual(artifact["model"].get_params()["class_weight"], "balanced_subsample")
            self.assertGreaterEqual(artifact["training"]["fit_seconds"], 0)

    def test_training_appears_in_the_journal(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = Path(tmpdir) / "journal.jsonl"
            for candidate_id in ["first", "second"]:
                train_candidate(self.split, self.params, FEATURES, candidate_id, candidates_dir=Path(tmpdir), journal_path=journal)
            entries = [json.loads(line) for line in journal.read_text().splitlines()]
            self.assertEqual([entry["candidate_id"] for entry in entries], ["first", "second"])
            self.assertEqual(entries[0]["train_payments"], 7 * 30)
            self.assertEqual(entries[0]["model_version"], compute_file_sha256(Path(tmpdir) / "first.joblib"))

    def test_an_existing_candidate_is_never_replaced(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            train_candidate(self.split, self.params, FEATURES, "dev", candidates_dir=tmpdir, journal_path=Path(tmpdir) / "journal.jsonl")
            with self.assertRaises(FileExistsError):
                train_candidate(self.split, self.params, FEATURES, "dev", candidates_dir=tmpdir, journal_path=Path(tmpdir) / "journal.jsonl")

    def test_missing_feature_is_reported(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with self.assertRaisesRegex(ValueError, "absent_feature"):
                train_candidate(self.split, self.params, FEATURES + ["absent_feature"], "dev", candidates_dir=tmpdir, journal_path=Path(tmpdir) / "journal.jsonl")


class TrainCandidateCommandTests(unittest.TestCase):
    def test_command_on_a_small_development_window_keeps_the_seminar_forest(self):
        repo_params = Path("params.yaml").resolve()
        with tempfile.TemporaryDirectory() as tmpdir, contextlib.chdir(tmpdir):
            shutil.copy(repo_params, "params.yaml")
            Path("models").mkdir()
            seminar_forest("models/baseline.joblib")
            before = compute_file_sha256("models/baseline.joblib")
            feature_table().to_pickle("test.pkl")

            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                main(["--features", "test.pkl", "--decision", "2018-07-24T00:00:00Z", "--train-days", "7", "--candidate-id", "dev"])

            self.assertEqual(compute_file_sha256("models/baseline.joblib"), before)
            self.assertTrue(Path("models/candidates/dev.joblib").exists())
            self.assertTrue(Path("models/candidates/dev-data/split.json").exists())
            entry = json.loads(Path("results/candidates/journal.jsonl").read_text().splitlines()[-1])
            self.assertEqual(entry["base_model_version"], before)
            self.assertIn("Entraînement : 2018-07-03 au 2018-07-09", output.getvalue())


if __name__ == "__main__":
    unittest.main()
