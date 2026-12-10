from pathlib import Path
import tempfile
import unittest

import joblib
import pandas as pd
from sklearn.dummy import DummyClassifier
import yaml

from fraud_detection.contracts import build_confirmations_table
from fraud_detection.metrics import select_daily_alerts
from fraud_detection.prepare import load_data
from fraud_detection.replay import (
    generate_daily_alerts,
    replay_day_features,
    run_replay_day,
)
from fraud_detection.scoring import compute_file_sha256


class _DummyScorer:
    def __init__(self, features, offset=0.0):
        self.features = tuple(features)
        self.model_version = f"dummy-v1-{offset}"
        self.offset = offset

    def score(self, feature_dict):
        score = min(1.0, max(0.0, float(feature_dict["TX_AMOUNT"]) / 1000.0 + self.offset))
        return {"score": score, "model_version": self.model_version}


class ReplayDayFeaturesTests(unittest.TestCase):
    def setUp(self):
        self.params = yaml.safe_load(Path("params.yaml").read_text())
        self.transactions = pd.DataFrame({
            "TRANSACTION_ID": [1, 2, 3, 4],
            "CUSTOMER_ID": [10, 10, 99, 10],
            "TERMINAL_ID": [100, 100, 200, 100],
            "TX_DATETIME": pd.to_datetime(
                [
                    "2018-06-26 10:00:00",
                    "2018-07-02 15:00:00",
                    "2018-07-03 09:00:00",
                    "2018-07-03 10:00:00",
                ],
                utc=True,
            ),
            "TX_AMOUNT": [50.0, 20.0, 75.0, 100.0],
            "TX_FRAUD": [1, 1, 1, 0],
        })

    def test_new_customer_exact_confirmation_boundary_and_hidden_future_labels(self):
        payments, confirmations = build_confirmations_table(self.transactions, delay_days=7)
        replayed = replay_day_features(payments, confirmations, "2018-07-03", self.params)

        self.assertEqual(replayed["TRANSACTION_ID"].tolist(), [3, 4])
        self.assertEqual(len(replayed.columns), 18)

        self.assertEqual(replayed.loc[0, "customer_count_7d"], 0)
        self.assertEqual(replayed.loc[0, "customer_mean_7d"], 0)
        self.assertEqual(replayed.loc[0, "terminal_count_7d"], 0)

        self.assertEqual(replayed.loc[1, "terminal_count_7d"], 1)
        self.assertEqual(replayed.loc[1, "terminal_risk_7d"], 1.0)

        modified = self.transactions.copy()
        modified.loc[1:, "TX_FRAUD"] = 1 - modified.loc[1:, "TX_FRAUD"]
        payments_mod, confirmations_mod = build_confirmations_table(modified, delay_days=7)
        replayed_mod = replay_day_features(payments_mod, confirmations_mod, "2018-07-03", self.params)
        pd.testing.assert_frame_equal(replayed, replayed_mod)

    def test_matches_seminar_july_3_features_when_prepared_data_exists(self):
        prepared_test = Path("data/prepared/test.pkl")
        if not prepared_test.exists():
            self.skipTest("data/prepared/test.pkl absent localement")

        expected_all = pd.read_pickle(prepared_test)
        day_start = pd.Timestamp("2018-07-03", tz="UTC")
        day_end = pd.Timestamp("2018-07-04", tz="UTC")
        expected = expected_all.loc[
            (expected_all["TX_DATETIME"] >= day_start) & (expected_all["TX_DATETIME"] < day_end)
        ].reset_index(drop=True)

        raw_data, _ = load_data(self.params)
        payments, confirmations = build_confirmations_table(raw_data, delay_days=self.params["label_delay_days"])
        replayed = replay_day_features(payments, confirmations, "2018-07-03", self.params)

        feature_cols = [col for col in replayed.columns if col not in ("TRANSACTION_ID", "TX_DATETIME")]
        self.assertEqual(len(feature_cols), 16)
        self.assertEqual(replayed["TRANSACTION_ID"].tolist(), expected["TRANSACTION_ID"].tolist())
        pd.testing.assert_frame_equal(replayed[feature_cols], expected[feature_cols])


class ScoreLoggingAndAlertsTests(unittest.TestCase):
    def setUp(self):
        self.params = yaml.safe_load(Path("params.yaml").read_text())
        self.transactions = pd.DataFrame({
            "TRANSACTION_ID": [10, 20, 30],
            "CUSTOMER_ID": [1, 2, 3],
            "TERMINAL_ID": [10, 20, 30],
            "TX_DATETIME": pd.to_datetime(
                ["2018-07-03 08:00:00", "2018-07-03 09:00:00", "2018-07-03 10:00:00"],
                utc=True,
            ),
            "TX_AMOUNT": [100.0, 250.0, 100.0],
            "TX_FRAUD": [0, 1, 0],
        })
        self.scorer_fixed = _DummyScorer(["TX_AMOUNT"], offset=0.0)
        self.scorer_weekly = _DummyScorer(["TX_AMOUNT"], offset=0.1)

    def test_score_log_overwrites_replayed_day_and_separates_strategies(self):
        payments, confirmations = build_confirmations_table(self.transactions, delay_days=7)
        with tempfile.TemporaryDirectory() as tmpdir:
            res1 = run_replay_day(
                payments, confirmations, "2018-07-03", self.params,
                strategy="fixed", run_id="trial-1", output_dir=tmpdir, scorer=self.scorer_fixed,
            )
            # Relancer la même journée dans le même essai conserve exactement le même nombre de lignes
            res2 = run_replay_day(
                payments, confirmations, "2018-07-03", self.params,
                strategy="fixed", run_id="trial-1", output_dir=tmpdir, scorer=self.scorer_fixed,
            )
            res_other = run_replay_day(
                payments, confirmations, "2018-07-03", self.params,
                strategy="weekly", run_id="trial-1", output_dir=tmpdir, scorer=self.scorer_weekly,
            )

            self.assertEqual(res1["log_path"], res2["log_path"])
            self.assertNotEqual(res1["log_path"], res_other["log_path"])

            df_fixed = pd.read_csv(res2["log_path"])
            df_weekly = pd.read_csv(res_other["log_path"])
            self.assertEqual(len(df_fixed), 3)
            self.assertEqual(len(df_weekly), 3)
            for col in ["TRANSACTION_ID", "TX_DATETIME", "score", "model_version", "strategy", "run_id"]:
                self.assertIn(col, df_fixed.columns)

    def test_run_replay_day_uses_real_joblib_scorer(self):
        payments, confirmations = build_confirmations_table(self.transactions, delay_days=7)
        model = DummyClassifier(strategy="constant", constant=1)
        model.fit(pd.DataFrame({"TX_AMOUNT": [10.0, 20.0]}), [0, 1])

        with tempfile.TemporaryDirectory() as tmpdir:
            model_path = Path(tmpdir) / "dummy.joblib"
            joblib.dump({"model": model, "features": ["TX_AMOUNT"]}, model_path)
            expected_version = compute_file_sha256(model_path)

            res = run_replay_day(
                payments, confirmations, "2018-07-03", self.params,
                strategy="fixed", run_id="trial-real", output_dir=tmpdir, model_path=model_path,
            )
            df = pd.read_csv(res["log_path"])
            self.assertEqual(len(df), 3)
            self.assertTrue((df["model_version"] == expected_version).all())
            self.assertTrue((df["score"] == 1.0).all())

    def test_daily_alerts_tie_breaking_and_small_batch_without_labels(self):
        # Aucune colonne TX_FRAUD présente ; deux scores égaux (0.5) sur tx 200 et tx 100
        scores_df = pd.DataFrame({
            "TRANSACTION_ID": [300, 200, 100],
            "TX_DATETIME": ["2018-07-03T12:00:00Z", "2018-07-03T11:00:00Z", "2018-07-03T10:00:00Z"],
            "score": [0.9, 0.5, 0.5],
        })
        alerts = select_daily_alerts(scores_df, top_k=100)
        # Moins de 100 paiements -> garde les 3 ; score décroissant puis TRANSACTION_ID croissant (100 avant 200)
        self.assertEqual(alerts["TRANSACTION_ID"].tolist(), [300, 100, 200])

    def test_daily_alerts_match_seminar_predictions_on_july_3(self):
        pred_path = Path("reports/predictions.csv.gz")
        if not pred_path.exists():
            self.skipTest("reports/predictions.csv.gz absent localement")

        preds = pd.read_csv(pred_path)
        preds["TX_DATETIME"] = pd.to_datetime(preds["TX_DATETIME"], utc=True)
        july_3 = preds.loc[
            (preds["TX_DATETIME"] >= pd.Timestamp("2018-07-03", tz="UTC"))
            & (preds["TX_DATETIME"] < pd.Timestamp("2018-07-04", tz="UTC"))
        ].copy()

        expected_top_100 = (
            july_3.sort_values(["score", "TRANSACTION_ID"], ascending=[False, True])
            .head(100)["TRANSACTION_ID"]
            .tolist()
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            log_path = Path(tmpdir) / "scores.csv"
            july_3[["TRANSACTION_ID", "TX_DATETIME", "score"]].to_csv(log_path, index=False)
            alerts = generate_daily_alerts(log_path, top_k=100)
            self.assertEqual(len(alerts), 100)
            self.assertEqual(alerts["TRANSACTION_ID"].tolist(), expected_top_100)


if __name__ == "__main__":
    unittest.main()
