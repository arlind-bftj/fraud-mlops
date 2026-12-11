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

from fraud_detection import alert_replay
from fraud_detection.alert_replay import run_alert_replay
from fraud_detection.confirmed import confirmed_report
from fraud_detection.contracts import build_confirmations_table
from fraud_detection.prepare import make_features
from fraud_detection.scoring import DEFAULT_MODEL_PATH, FraudScorer, compute_file_sha256
from fraud_detection.train import build_feature_sets

PARAMS = yaml.safe_load(Path("params.yaml").read_text(encoding="utf-8"))
BASELINE_SHA256 = "cd962613661d0c86b77489a60a3b99674048b3b8885d8d91989214de25cecacd"


def make_alert_history(first_day="2018-05-01", last_day="2018-07-16", per_day=20, frauds_per_day=4, low_ranges=()):
    rows, tx_id = [], 1
    ranges = [(pd.Timestamp(start, tz="UTC"), pd.Timestamp(end, tz="UTC")) for start, end in low_ranges]
    for day_idx, day in enumerate(pd.date_range(first_day, last_day, tz="UTC")):
        low_regime = any(start <= day < end for start, end in ranges)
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
    model = RandomForestClassifier(n_estimators=10, max_depth=5, min_samples_leaf=2, class_weight="balanced_subsample", random_state=cfg["seed"], n_jobs=1)
    model.fit(features.loc[train_mask, feature_cols], raw.loc[train_mask, "TX_FRAUD"])
    joblib.dump({"model": model, "features": feature_cols}, path)
    return feature_cols


class AlertReplayTests(unittest.TestCase):
    def setUp(self):
        self.params = dict(PARAMS, top_k=4, random_forest={"n_estimators": 10, "max_depth": 5, "min_samples_leaf": 2, "n_jobs": 1})

    def _run_alert(self, tmp, raw, run_id, base_path, **overrides):
        kwargs = dict(start="2018-06-15", end="2018-07-05", reference_recall=0.95, train_days=14, validation_days=7, top_k=4, output_dir=tmp / "replay", model_path=base_path, raw=raw)
        kwargs.update(overrides)
        return run_alert_replay(self.params, run_id, **kwargs)

    def test_stable_case_keeps_model_and_logs_decisions(self):
        raw = make_alert_history(low_ranges=())
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            base_path = tmp / "baseline.joblib"
            build_initial_model(raw, base_path, train_end="2018-06-05", params=self.params)
            base_sha = compute_file_sha256(base_path)

            report, files = self._run_alert(tmp, raw, "alert-stable", base_path)

            self.assertEqual(compute_file_sha256(base_path), base_sha)
            self.assertTrue(all(Path(p).exists() for p in files))
            self.assertEqual((report["triggered_dates"], report["final_model_version"]), ([], base_sha))
            self.assertEqual(report["retraining_counts"], {"decisions": 20, "triggered": 0, "trained": 0, "accepted": 0, "rejected": 0, "unavailable": 0, "skipped": 0, "not_triggered": 20})

            decisions = [json.loads(line) for line in files[3].read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(decisions), 20)
            self.assertTrue(all(d["reason"] == "insufficient_confirmed_days" for d in decisions[:14]))
            self.assertTrue(all(d["reason"] == "within_threshold" and abs(d["recall_7d"] - 1.0) < 1e-12 for d in decisions[14:]))
            self.assertTrue(all((not d["should_retrain"]) and (not d["trained"]) and d["decision"] == "not_triggered" and d["replacement"] == "kept" for d in decisions))
            self.assertTrue((pd.read_csv(files[0])["model_version"] == base_sha).all())

    def test_alert_case_trains_candidate_replaces_model_and_traces_trigger_recall(self):
        raw = make_alert_history(low_ranges=[("2018-06-05", "2018-07-17")])
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            base_path = tmp / "baseline.joblib"
            feature_cols = build_initial_model(raw, base_path, train_end="2018-06-05", params=self.params)
            base_sha = compute_file_sha256(base_path)

            report, files = self._run_alert(tmp, raw, "alert-drop", base_path)

            self.assertEqual((report["triggered_dates"], report["retraining_counts"]["triggered"], report["retraining_counts"]["trained"], report["retraining_counts"]["accepted"]), (["2018-06-29"], 1, 1, 1))
            decisions = [json.loads(line) for line in files[3].read_text(encoding="utf-8").splitlines()]
            trigger_day = next(d for d in decisions if d["decision_date"] == "2018-06-29")
            cand_sha = trigger_day["candidate_model_version"]

            self.assertEqual((trigger_day["should_retrain"], trigger_day["reason"], trigger_day["trained"], trigger_day["decision"], trigger_day["replacement"]), (True, "recall_drop", True, "accepted", "replaced"))
            self.assertEqual((trigger_day["window_start"], trigger_day["window_end"], trigger_day["validation_end"]), ("2018-06-15", "2018-06-21", "2018-06-21"))
            self.assertEqual((trigger_day["active_model_version_before"], trigger_day["active_model_version_after"], report["final_model_version"]), (base_sha, cand_sha, cand_sha))
            self.assertNotEqual(cand_sha, base_sha)
            self.assertTrue(Path(trigger_day["candidate_model_path"]).exists())

            scores = pd.read_csv(files[0])
            scores["TX_DATETIME"] = pd.to_datetime(scores["TX_DATETIME"], utc=True)
            before_trigger = scores.loc[scores["TX_DATETIME"] < pd.Timestamp("2018-06-29", tz="UTC")]
            after_trigger = scores.loc[scores["TX_DATETIME"] >= pd.Timestamp("2018-06-29", tz="UTC")]

            # verifie que le recall_7d du journal correspond exactement aux scores avant le declenchement
            _, confirmations = build_confirmations_table(raw, delay_days=self.params["label_delay_days"])
            summary_7d, _ = confirmed_report(before_trigger, confirmations, as_of="2018-06-29T00:00:00Z", top_k=4)
            self.assertAlmostEqual(trigger_day["recall_7d"], summary_7d["recall_at_k"])
            self.assertLess(trigger_day["recall_7d"], 0.90)
            self.assertTrue((before_trigger["model_version"] == base_sha).all() and (after_trigger["model_version"] == cand_sha).all())

            # verifie que les scores ecrits correspondent aux scorers actif puis remplace
            all_features = make_features(raw, self.params["history_windows_days"], self.params.get("terminal_windows_days"), self.params["label_delay_days"], self.params.get("amount_ratios", False))
            merged = raw[["TRANSACTION_ID", "TX_DATETIME"]].join(all_features[feature_cols])
            for subset, scorer_path in [(before_trigger, base_path), (after_trigger, trigger_day["candidate_model_path"])]:
                row = merged.loc[merged["TRANSACTION_ID"] == subset.iloc[0]["TRANSACTION_ID"]].iloc[0]
                expected = FraudScorer(scorer_path).score({name: float(row[name]) for name in feature_cols})
                self.assertAlmostEqual(float(subset.iloc[0]["score"]), expected["score"], places=12)

    def test_cooldown_blocks_retrigger_for_seven_confirmed_days_then_retriggers(self):
        raw = make_alert_history(low_ranges=[("2018-05-25", "2018-06-29")])
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            base_path = tmp / "baseline.joblib"
            build_initial_model(raw, base_path, train_end="2018-05-25", params=self.params)

            report, files = self._run_alert(tmp, raw, "alert-cooldown", base_path, end="2018-07-16")

            self.assertEqual(report["triggered_dates"], ["2018-06-29", "2018-07-13"])
            by_date = {d["decision_date"]: d for d in (json.loads(line) for line in files[3].read_text(encoding="utf-8").splitlines())}
            self.assertEqual(by_date["2018-06-29"]["decision"], "accepted")

            for day in (d.strftime("%Y-%m-%d") for d in pd.date_range("2018-06-30", "2018-07-12")):
                row = by_date[day]
                self.assertEqual((row["reason"], row["should_retrain"], row["trained"], row["last_retrain_date"]), ("cooldown_active", False, False, "2018-06-29"))

            retrigger = by_date["2018-07-13"]
            self.assertEqual((retrigger["should_retrain"], retrigger["reason"], retrigger["confirmed_days_since_retrain"], retrigger["window_start"], retrigger["window_end"]), (True, "recall_drop", 7, "2018-06-29", "2018-07-05"))

    def test_journal_isolation_and_anti_leakage(self):
        raw = make_alert_history(low_ranges=[("2018-06-05", "2018-07-17")])
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            base_path = tmp / "baseline.joblib"
            build_initial_model(raw, base_path, train_end="2018-06-05", params=self.params)

            replay_dir = tmp / "replay"
            fixed_scores = replay_dir / "shared-run" / "fixed" / "scores.csv"
            weekly_decisions = replay_dir / "shared-run" / "weekly" / "decisions.jsonl"
            for path, text in [(fixed_scores, "fixed-sentinel\n"), (weekly_decisions, "weekly-sentinel\n")]:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")

            clean_rep, clean_files = self._run_alert(tmp, raw, "shared-run", base_path)
            self.assertTrue(all(Path(p).parent == replay_dir / "shared-run" / "alert" for p in clean_files))
            self.assertEqual((fixed_scores.read_text(encoding="utf-8"), weekly_decisions.read_text(encoding="utf-8")), ("fixed-sentinel\n", "weekly-sentinel\n"))

            tampered = raw.copy()
            # le 22 juin a 12h est confirme le 29 juin a 12h, donc apres la decision du 29 a 00h UTC
            june_22 = (tampered["TX_DATETIME"] >= "2018-06-22") & (tampered["TX_DATETIME"] < "2018-06-23")
            tampered.loc[june_22, "TX_FRAUD"] = 1 - tampered.loc[june_22, "TX_FRAUD"]
            tampered.loc[tampered["TX_DATETIME"] >= "2018-06-29", ["TX_AMOUNT", "TX_FRAUD"]] = [999.0, 1]
            tampered_rep, tampered_files = self._run_alert(tmp, tampered, "tampered-run", base_path)

            clean_until_29 = [d for d in clean_rep["decisions"] if d["decision_date"] <= "2018-06-29"]
            tampered_until_29 = [d for d in tampered_rep["decisions"] if d["decision_date"] <= "2018-06-29"]
            for d_clean, d_tampered in zip(clean_until_29, tampered_until_29):
                for key in ("should_retrain", "reason", "recall_7d", "decision", "replacement", "train_start", "validation_end", "active_recall_at_k", "candidate_recall_at_k"):
                    self.assertEqual(d_clean[key], d_tampered[key])

            clean_scores, tampered_scores = pd.read_csv(clean_files[0]), pd.read_csv(tampered_files[0])
            clean_pre = clean_scores.loc[clean_scores["TX_DATETIME"] < "2018-06-29T00:00:00Z"].reset_index(drop=True)
            tampered_pre = tampered_scores.loc[tampered_scores["TX_DATETIME"] < "2018-06-29T00:00:00Z"].reset_index(drop=True)
            pd.testing.assert_frame_equal(clean_pre[["TRANSACTION_ID", "TX_DATETIME", "score", "model_version"]], tampered_pre[["TRANSACTION_ID", "TX_DATETIME", "score", "model_version"]])

    def test_cli_auto_reference_recall_and_invalid_dates(self):
        raw = make_alert_history(low_ranges=())
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            params_path = tmp / "params.yaml"
            params_path.write_text(yaml.safe_dump(self.params), encoding="utf-8")
            base_path = tmp / "baseline.joblib"
            feature_cols = build_initial_model(raw, base_path, train_end="2018-06-05", params=self.params)

            with self.assertRaises(ValueError):
                self._run_alert(tmp, raw, "bad-dates", base_path, start="2018-07-10", end="2018-07-10")

            features = make_features(raw, self.params["history_windows_days"], self.params.get("terminal_windows_days"), self.params["label_delay_days"], self.params.get("amount_ratios", False))
            val_mask = (raw["TX_DATETIME"] >= "2018-06-05") & (raw["TX_DATETIME"] < "2018-06-12")
            val_path = tmp / "validation.pkl"
            pd.concat([raw.loc[val_mask, ["TRANSACTION_ID", "TX_DATETIME", "TX_FRAUD"]], features.loc[val_mask, feature_cols]], axis=1).to_pickle(val_path)

            output = io.StringIO()
            with patch.object(alert_replay, "load_data", return_value=(raw, {})):
                with contextlib.redirect_stdout(output):
                    code = alert_replay.main(["--mode", "verification", "--train-days", "14", "--validation-days", "7", "--top-k", "4", "--run-id", "cli-test", "--output-dir", str(tmp / "replay"), "--model-path", str(base_path), "--validation-path", str(val_path), "--params-path", str(params_path)])

            self.assertEqual(code, 0)
            run_dir = tmp / "replay" / "cli-test" / "alert"
            for name in ("scores.csv", "alerts.csv", "daily.csv", "decisions.jsonl", "report.json"):
                self.assertTrue((run_dir / name).exists())
            report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
            self.assertEqual((report["period_start"], report["period_end_excluded"]), ("2018-07-03", "2018-07-17"))
            self.assertAlmostEqual(report["reference_recall"], 1.0)
            self.assertIn("Décisions : 14", output.getvalue())

        if DEFAULT_MODEL_PATH.exists():
            self.assertEqual(compute_file_sha256(DEFAULT_MODEL_PATH), BASELINE_SHA256)


if __name__ == "__main__":
    unittest.main()
