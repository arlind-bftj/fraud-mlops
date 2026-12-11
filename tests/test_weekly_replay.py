import contextlib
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

from fraud_detection import weekly_replay
from fraud_detection.prepare import make_features
from fraud_detection.scoring import FraudScorer, compute_file_sha256
from fraud_detection.train import build_feature_sets
from fraud_detection.weekly_replay import run_weekly_replay, weekly_schedule

PARAMS = yaml.safe_load(Path("params.yaml").read_text(encoding="utf-8"))


def make_regime_history(first_day="2018-05-01", last_day="2018-07-16", per_day=20, frauds_per_day=4):
    rows, tx_id = [], 1
    low_1, high, low_2 = pd.Timestamp("2018-06-05", tz="UTC"), pd.Timestamp("2018-06-19", tz="UTC"), pd.Timestamp("2018-06-26", tz="UTC")
    for day_idx, day in enumerate(pd.date_range(first_day, last_day, tz="UTC")):
        low_regime = (low_1 <= day < high) or (day >= low_2)
        for idx in range(per_day):
            fraud = int(idx >= per_day - frauds_per_day)
            amount = (10.0 + idx if low_regime else 500.0 + idx) if fraud else 100.0 + idx
            rows.append({"TRANSACTION_ID": tx_id, "TX_DATETIME": day + pd.Timedelta(hours=12), "CUSTOMER_ID": 1 + day_idx, "TERMINAL_ID": 1 + day_idx, "TX_AMOUNT": amount, "TX_FRAUD": fraud})
            tx_id += 1
    return pd.DataFrame(rows)


def build_initial_model(raw, path, train_end="2018-06-05", params=None):
    cfg = params or PARAMS
    features = make_features(raw, cfg["history_windows_days"], cfg.get("terminal_windows_days"), cfg["label_delay_days"], cfg.get("amount_ratios", False))
    feature_cols = build_feature_sets(list(features.columns))["terminal_ratios"]
    train_mask = raw["TX_DATETIME"] < pd.Timestamp(train_end, tz="UTC")
    model = RandomForestClassifier(n_estimators=10, max_depth=5, min_samples_leaf=2, class_weight="balanced_subsample", random_state=cfg["seed"])
    model.fit(features.loc[train_mask, feature_cols], raw.loc[train_mask, "TX_FRAUD"])
    joblib.dump({"model": model, "features": feature_cols}, path)
    return feature_cols


class WeeklyReplayTests(unittest.TestCase):
    def setUp(self):
        self.params = dict(PARAMS, top_k=4, random_forest={"n_estimators": 10, "max_depth": 5, "min_samples_leaf": 2, "n_jobs": 1})
        self.raw = make_regime_history()

    def test_weekly_schedule_dates_and_invalid_inputs(self):
        verif = weekly_schedule("2018-07-03", "2018-07-17")
        comparison = weekly_schedule("2018-07-17", "2018-09-25")
        self.assertEqual([d.strftime("%Y-%m-%d") for d in verif], ["2018-07-03", "2018-07-10"])
        self.assertEqual((len(comparison), comparison[0].strftime("%Y-%m-%d"), comparison[-1].strftime("%Y-%m-%d")), (10, "2018-07-17", "2018-09-18"))
        for args in [("2018-07-03", "2018-07-17", 0), ("2018-07-03", "2018-07-17", True), ("2018-07-17", "2018-07-17", 7), ("2018-07-18", "2018-07-17", 7)]:
            with self.assertRaises(ValueError):
                weekly_schedule(*args)

    def test_weekly_replay_traces_rejected_activates_accepted_and_preserves_past_scores(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            base_path = tmp / "baseline.joblib"
            feature_cols = build_initial_model(self.raw, base_path, params=self.params)
            base_sha = compute_file_sha256(base_path)
            report, files = run_weekly_replay(self.params, "weekly-unit", start="2018-07-03", end="2018-07-17", train_days=14, validation_days=7, top_k=4, output_dir=tmp / "replay", model_path=base_path, raw=self.raw)

            self.assertEqual(compute_file_sha256(base_path), base_sha)
            self.assertTrue(all(Path(p).exists() for p in files))
            self.assertEqual(report["scheduled_dates"], ["2018-07-03", "2018-07-10"])
            self.assertEqual(report["retraining_counts"], {"scheduled": 2, "trained": 2, "accepted": 1, "rejected": 1, "unavailable": 0, "skipped": 0})

            first, second = [json.loads(line) for line in Path(files[-2]).read_text(encoding="utf-8").splitlines()]
            cand_sha = second["candidate_model_version"]
            self.assertEqual((first["scheduled_date"], first["trained"], first["decision"], first["active_model_version_after"]), ("2018-07-03", True, "rejected", base_sha))
            self.assertTrue(Path(first["candidate_model_path"]).exists())
            self.assertEqual((second["scheduled_date"], second["trained"], second["decision"], second["active_model_version_after"], report["final_model_version"]), ("2018-07-10", True, "accepted", cand_sha, cand_sha))
            self.assertNotEqual(cand_sha, base_sha)

            scores = pd.read_csv(files[0])
            scores["TX_DATETIME"] = pd.to_datetime(scores["TX_DATETIME"], utc=True)
            week_1 = scores.loc[scores["TX_DATETIME"] < pd.Timestamp("2018-07-10", tz="UTC")]
            week_2 = scores.loc[scores["TX_DATETIME"] >= pd.Timestamp("2018-07-10", tz="UTC")]
            self.assertTrue((week_1["model_version"] == base_sha).all() and (week_2["model_version"] == cand_sha).all())

            # verifie que les scores ecrits correspondent aux scorers actif puis accepte
            all_features = make_features(self.raw, self.params["history_windows_days"], self.params.get("terminal_windows_days"), self.params["label_delay_days"], self.params.get("amount_ratios", False))
            merged = self.raw[["TRANSACTION_ID", "TX_DATETIME"]].join(all_features[feature_cols])
            for subset, scorer_path in [(week_1, base_path), (week_2, second["candidate_model_path"])]:
                row = merged.loc[merged["TRANSACTION_ID"] == subset.iloc[0]["TRANSACTION_ID"]].iloc[0]
                expected = FraudScorer(scorer_path).score({name: float(row[name]) for name in feature_cols})
                self.assertAlmostEqual(float(subset.iloc[0]["score"]), expected["score"], places=12)

            self.assertEqual(pd.read_csv(files[2])["model_version"].tolist(), [base_sha] * 7 + [cand_sha] * 7)

    def test_insufficient_history_is_skipped_then_later_date_trains(self):
        short_raw = make_regime_history(first_day="2018-06-19", last_day="2018-07-16")
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            base_path = tmp / "baseline.joblib"
            build_initial_model(short_raw, base_path, train_end="2018-06-26", params=self.params)
            base_sha = compute_file_sha256(base_path)

            report, files = run_weekly_replay(self.params, "short-history", start="2018-07-03", end="2018-07-17", train_days=7, validation_days=7, top_k=4, output_dir=tmp / "replay", model_path=base_path, raw=short_raw)

            d1, d2 = [json.loads(line) for line in Path(files[-2]).read_text(encoding="utf-8").splitlines()]
            self.assertEqual((d1["trained"], d1["decision"], d1["active_model_version_after"]), (False, "skipped", base_sha))
            self.assertIn("Historique insuffisant", d1["reason"])
            self.assertEqual((d2["trained"], d2["train_start"], d2["validation_end"]), (True, "2018-06-19", "2018-07-02"))
            self.assertEqual((report["retraining_counts"]["skipped"], report["retraining_counts"]["trained"]), (1, 1))

    def test_anti_leakage_future_payments_and_unconfirmed_labels_do_not_affect_decisions_or_past_scores(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            base_path = tmp / "baseline.joblib"
            build_initial_model(self.raw, base_path, params=self.params)
            clean_rep, clean_files = run_weekly_replay(self.params, "clean", start="2018-07-03", end="2018-07-17", train_days=14, validation_days=7, top_k=4, output_dir=tmp / "replay", model_path=base_path, raw=self.raw)

            tampered = self.raw.copy()
            # le 3 juillet a 12h n'est confirme que le 10 juillet a 12h, donc apres la decision du 10 a 00h UTC
            july_3 = (tampered["TX_DATETIME"] >= "2018-07-03") & (tampered["TX_DATETIME"] < "2018-07-04")
            tampered.loc[july_3, "TX_FRAUD"] = 1 - tampered.loc[july_3, "TX_FRAUD"]
            tampered.loc[tampered["TX_DATETIME"] >= "2018-07-10", ["TX_AMOUNT", "TX_FRAUD"]] = [999.0, 1]
            tampered_rep, tampered_files = run_weekly_replay(self.params, "tampered", start="2018-07-03", end="2018-07-17", train_days=14, validation_days=7, top_k=4, output_dir=tmp / "replay", model_path=base_path, raw=tampered)

            for idx in range(2):
                for key in ("decision", "train_start", "train_end", "validation_start", "validation_end", "active_recall_at_k", "candidate_recall_at_k"):
                    self.assertEqual(clean_rep["decisions"][idx][key], tampered_rep["decisions"][idx][key])
            clean_scores, tampered_scores = pd.read_csv(clean_files[0]), pd.read_csv(tampered_files[0])
            clean_w1 = clean_scores.loc[clean_scores["TX_DATETIME"] < "2018-07-10T00:00:00Z"].reset_index(drop=True)
            tampered_w1 = tampered_scores.loc[tampered_scores["TX_DATETIME"] < "2018-07-10T00:00:00Z"].reset_index(drop=True)
            pd.testing.assert_frame_equal(clean_w1[["TRANSACTION_ID", "TX_DATETIME", "score", "model_version"]], tampered_w1[["TRANSACTION_ID", "TX_DATETIME", "score", "model_version"]])

    def test_cli_runs_weekly_replay_and_writes_expected_files(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            params_path = tmp / "params.yaml"
            params_path.write_text(yaml.safe_dump(self.params), encoding="utf-8")
            base_path = tmp / "baseline.joblib"
            build_initial_model(self.raw, base_path, params=self.params)

            output = io.StringIO()
            with patch.object(weekly_replay, "load_data", return_value=(self.raw, {})):
                with contextlib.redirect_stdout(output):
                    code = weekly_replay.main(["--mode", "verification", "--train-days", "14", "--validation-days", "7", "--top-k", "4", "--run-id", "cli-test", "--output-dir", str(tmp / "replay"), "--model-path", str(base_path), "--params-path", str(params_path)])

            self.assertEqual(code, 0)
            run_dir = tmp / "replay" / "cli-test" / "weekly"
            for name in ("scores.csv", "decisions.jsonl", "report.json"):
                self.assertTrue((run_dir / name).exists())
            self.assertIn("Echeances prevues : 2", output.getvalue())


if __name__ == "__main__":
    unittest.main()
