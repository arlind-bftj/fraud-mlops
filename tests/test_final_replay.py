import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import joblib
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
import yaml

from fraud_detection import final_replay, retrain_trigger
from fraud_detection.final_replay import ProtocolMismatchError, check_protocol, compare_summaries, comparison_markdown, load_protocol, run_strategy
from fraud_detection.metrics import evaluate
from fraud_detection.prepare import make_features
from fraud_detection.train import build_feature_sets

PARAMS = yaml.safe_load(Path("params.yaml").read_text(encoding="utf-8"))
PROTOCOL = load_protocol()


def make_history(first_day="2018-05-01", last_day="2018-07-04", per_day=20, frauds_per_day=4):
    rows, tx_id = [], 1
    for day_idx, day in enumerate(pd.date_range(first_day, last_day, tz="UTC")):
        for idx in range(per_day):
            fraud = int(idx >= per_day - frauds_per_day)
            # une fraude sur deux a un petit montant pour que le modèle ne soit pas parfait
            amount = (500.0 + idx if idx % 2 else 20.0 + idx) if fraud else 100.0 + idx
            rows.append({"TRANSACTION_ID": tx_id, "TX_DATETIME": day + pd.Timedelta(hours=8 + idx // 2), "CUSTOMER_ID": 1 + (tx_id % 15), "TERMINAL_ID": 1 + (tx_id % 25), "TX_AMOUNT": amount, "TX_FRAUD": fraud})
            tx_id += 1
    return pd.DataFrame(rows)


def build_model(raw, path, params):
    features = make_features(raw, params["history_windows_days"], params["terminal_windows_days"], params["label_delay_days"], params["amount_ratios"])
    columns = build_feature_sets(list(features.columns))["terminal_ratios"]
    train = raw["TX_DATETIME"] < pd.Timestamp("2018-06-05", tz="UTC")
    model = RandomForestClassifier(n_estimators=10, max_depth=5, min_samples_leaf=2, class_weight="balanced_subsample", random_state=0, n_jobs=1)
    model.fit(features.loc[train, columns], raw.loc[train, "TX_FRAUD"])
    joblib.dump({"model": model, "features": columns}, path)
    return model, features, columns


class ProtocolTests(unittest.TestCase):
    def test_frozen_protocol_matches_params_and_code(self):
        self.assertTrue(check_protocol(PROTOCOL, PARAMS))
        self.assertEqual(PROTOCOL["periods"]["comparison"], {"start": "2018-07-17", "end_excluded": "2018-09-25"})
        self.assertEqual(PROTOCOL["periods"]["last_labels_included"], "2018-10-01")
        self.assertEqual(PROTOCOL["alerts_per_day"], 100)
        self.assertEqual(PROTOCOL["initial_model"]["sha256"], "cd962613661d0c86b77489a60a3b99674048b3b8885d8d91989214de25cecacd")
        self.assertAlmostEqual(PROTOCOL["strategies"]["alert"]["reference_recall"], 423 / 557)
        self.assertEqual(len(PROTOCOL["_sha256"]), 64)

    def test_any_difference_is_reported_before_running(self):
        changed = copy.deepcopy(PARAMS)
        changed["top_k"] = 50
        changed["replay"]["modes"]["comparison"]["end"] = "2018-09-18"
        with self.assertRaises(ProtocolMismatchError) as caught:
            check_protocol(PROTOCOL, changed)
        self.assertIn("params.top_k : 50 au lieu de 100", str(caught.exception))
        self.assertIn("params.replay.modes.comparison.end", str(caught.exception))
        with patch.object(retrain_trigger, "DEFAULT_DROP_THRESHOLD", 0.03):
            with self.assertRaisesRegex(ProtocolMismatchError, "DEFAULT_DROP_THRESHOLD"):
                check_protocol(PROTOCOL, PARAMS)

    def test_another_initial_model_is_refused(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "other.joblib"
            path.write_bytes(b"not the seminar forest")
            with self.assertRaisesRegex(ProtocolMismatchError, "empreinte du modèle de départ"):
                check_protocol(PROTOCOL, PARAMS, model_path=path)

    def test_final_period_needs_explicit_confirmation(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            final_replay.main(["--strategy", "fixed", "--mode", "comparison"])


class ThreeStrategiesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.params = dict(PARAMS, top_k=4, random_forest={"n_estimators": 10, "max_depth": 5, "min_samples_leaf": 2, "n_jobs": 1})
        cls.protocol = copy.deepcopy(PROTOCOL)
        cls.protocol["periods"]["verification"] = {"start": "2018-06-15", "end_excluded": "2018-06-29"}
        cls.protocol["alerts_per_day"] = 4
        cls.protocol["retraining"]["train_days"] = 14
        cls.protocol["strategies"]["alert"]["reference_recall"] = 0.95
        cls.raw = make_history()
        cls.tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls.tmp.name)
        cls.model_path = tmp / "baseline.joblib"
        cls.model, cls.features, cls.columns = build_model(cls.raw, cls.model_path, cls.params)
        cls.results = {}
        with contextlib.redirect_stdout(io.StringIO()):
            for strategy in final_replay.STRATEGIES:
                cls.results[strategy] = run_strategy(cls.protocol, cls.params, strategy, "verification", "unit", output_dir=tmp / "out", model_path=cls.model_path, raw=cls.raw)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_same_result_format_and_same_dataset_for_the_three_strategies(self):
        summaries = {name: result[0] for name, result in self.results.items()}
        keys = {name: set(summary) for name, summary in summaries.items()}
        self.assertEqual(keys["fixed"], keys["weekly"])
        self.assertEqual(keys["fixed"], keys["alert"])
        for field in ["transactions", "frauds", "alerts", "period_start", "period_end_excluded", "labels_until", "initial_model_version", "protocol_sha256"]:
            self.assertEqual(len({summary[field] for summary in summaries.values()}), 1, field)
        self.assertEqual(summaries["fixed"]["transactions"], 14 * 20)
        self.assertEqual(summaries["fixed"]["alerts"], 14 * 4)
        for name, (summary, files) in self.results.items():
            saved = json.loads(Path(files[-1]).read_text(encoding="utf-8"))
            self.assertEqual(saved, summary)
            self.assertEqual(Path(files[-1]).parent.name, name)
            for expected in ["scores.csv", "alerts.csv", "daily.csv", "decisions.jsonl", "report.json"]:
                self.assertTrue((Path(files[-1]).parent / expected).exists(), f"{name}/{expected}")

    def test_fixed_strategy_never_trains_and_matches_one_shot_scoring(self):
        summary = self.results["fixed"][0]
        self.assertEqual(summary["candidates_trained"], 0)
        self.assertEqual(summary["model_versions_used"], 1)
        period = (self.raw["TX_DATETIME"] >= pd.Timestamp("2018-06-15", tz="UTC")) & (self.raw["TX_DATETIME"] < pd.Timestamp("2018-06-29", tz="UTC"))
        expected, _ = evaluate(self.raw.loc[period], self.model.predict_proba(self.features.loc[period, self.columns])[:, 1], 4)
        for key in ["transactions", "frauds", "alerts", "detected_frauds"]:
            self.assertEqual(summary[key], expected[key], key)
        for key in ["recall_at_k", "precision_at_k", "average_precision"]:
            self.assertAlmostEqual(summary[key], expected[key], places=12, msg=key)

    def test_weekly_strategy_trains_on_each_scheduled_date(self):
        summary = self.results["weekly"][0]
        self.assertEqual(summary["candidates_trained"], 2)
        self.assertEqual(summary["candidates_accepted"] + summary["candidates_rejected"], 2)

    def test_comparison_table_and_smart_objective(self):
        comparison = compare_summaries([result[0] for result in self.results.values()], self.protocol)
        self.assertEqual([row["strategy"] for row in comparison["strategies"]], ["fixed", "weekly", "alert"])
        table = comparison_markdown(comparison)
        self.assertIn("| fixed |", table)
        self.assertIn("Objectif SMART 3 atteint", table)

        weekly = dict(self.results["weekly"][0], recall_at_k=0.80, candidates_trained=10)
        alert = dict(self.results["alert"][0], recall_at_k=0.77, candidates_trained=5)
        self.assertTrue(compare_summaries([self.results["fixed"][0], weekly, alert], self.protocol)["objective_met"])
        alert_too_many = dict(alert, candidates_trained=6)
        self.assertFalse(compare_summaries([self.results["fixed"][0], weekly, alert_too_many], self.protocol)["objective_met"])
        with self.assertRaises(ValueError):
            compare_summaries([self.results["fixed"][0], weekly], self.protocol)


if __name__ == "__main__":
    unittest.main()
