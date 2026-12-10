from pathlib import Path
import tempfile
import unittest

import pandas as pd
import yaml

from fraud_detection.confirmed import confirmed_report, confirmed_report_from_files
from fraud_detection.contracts import build_confirmations_table
from fraud_detection.metrics import evaluate
from fraud_detection.replay import generate_daily_alerts, run_replay_day


def make_payments():
    # 3 juillet : 8 paiements, 4 fraudes ; les 5 meilleurs scores contiennent 2 fraudes (id 1 et 3)
    july_3 = pd.DataFrame({
        "TRANSACTION_ID": [1, 2, 3, 4, 5, 6, 7, 8],
        "TX_DATETIME": pd.date_range("2018-07-03 08:00", periods=8, freq="h", tz="UTC"),
        "score": [0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2],
        "TX_FRAUD": [1, 0, 1, 0, 0, 1, 0, 1],
    })
    # 4 juillet : un paiement du soir n'est pas encore confirmé le 11 juillet à midi
    july_4 = pd.DataFrame({
        "TRANSACTION_ID": [9, 10],
        "TX_DATETIME": pd.to_datetime(["2018-07-04 08:00", "2018-07-04 20:00"], utc=True),
        "score": [0.95, 0.1],
        "TX_FRAUD": [1, 0],
    })
    return pd.concat([july_3, july_4], ignore_index=True)


class ConfirmedReportTests(unittest.TestCase):
    def setUp(self):
        self.payments = make_payments()
        _, self.confirmations = build_confirmations_table(self.payments, delay_days=7)
        self.scores = self.payments[["TRANSACTION_ID", "TX_DATETIME", "score"]]
        self.as_of = pd.Timestamp("2018-07-11 12:00", tz="UTC")

    def test_four_frauds_five_alerts_two_correct(self):
        summary, daily = confirmed_report(self.scores, self.confirmations, self.as_of, top_k=5)
        self.assertEqual(summary["frauds"], 4)
        self.assertEqual(summary["alerts"], 5)
        self.assertEqual(summary["detected_frauds"], 2)
        self.assertAlmostEqual(summary["recall_at_k"], 0.5)
        self.assertAlmostEqual(summary["precision_at_k"], 0.4)
        self.assertEqual(daily["day"].dt.strftime("%Y-%m-%d").tolist(), ["2018-07-03"])

    def test_pending_day_stays_out_until_every_label_arrives(self):
        summary, _ = confirmed_report(self.scores, self.confirmations, self.as_of, top_k=5)
        self.assertEqual(summary["confirmed_days"], ["2018-07-03"])
        self.assertEqual(summary["pending_days"], ["2018-07-04"])
        self.assertEqual(summary["transactions"], 8)

        # Une fois le dernier label arrivé, le 4 juillet entre dans le bilan
        later, _ = confirmed_report(self.scores, self.confirmations, "2018-07-11T20:00:00Z", top_k=5)
        self.assertEqual(later["confirmed_days"], ["2018-07-03", "2018-07-04"])
        self.assertEqual(later["pending_days"], [])
        self.assertEqual(later["frauds"], 5)

    def test_matches_baseline_formulas_on_confirmed_days(self):
        summary, _ = confirmed_report(self.scores, self.confirmations, self.as_of, top_k=5)
        july_3 = self.payments.iloc[:8]
        expected, _ = evaluate(july_3, july_3["score"], 5)
        for key in ["transactions", "frauds", "alerts", "detected_frauds", "recall_at_k", "precision_at_k", "average_precision"]:
            self.assertAlmostEqual(summary[key], expected[key], msg=key)

    def test_alerts_chosen_at_scoring_time_are_kept(self):
        # Le soir même, on avait retenu les paiements 6 et 8 : ce sont eux qui comptent
        alerts = self.scores.loc[self.scores["TRANSACTION_ID"].isin([6, 8])]
        summary, _ = confirmed_report(self.scores, self.confirmations, self.as_of, alerts=alerts, top_k=5)
        self.assertEqual(summary["alerts"], 2)
        self.assertEqual(summary["detected_frauds"], 2)
        self.assertAlmostEqual(summary["recall_at_k"], 0.5)
        self.assertAlmostEqual(summary["precision_at_k"], 1.0)

    def test_group_without_fraud_has_no_recall(self):
        no_fraud = self.payments.assign(TX_FRAUD=0)
        _, confirmations = build_confirmations_table(no_fraud, delay_days=7)
        summary, daily = confirmed_report(self.scores, confirmations, self.as_of, top_k=5)
        self.assertIsNone(summary["recall_at_k"])
        self.assertIsNone(summary["average_precision"])
        self.assertEqual(summary["precision_at_k"], 0.0)
        self.assertTrue(daily["recall_at_k"].isna().all())

    def test_nothing_confirmed_yet(self):
        summary, daily = confirmed_report(self.scores, self.confirmations, "2018-07-05T00:00:00Z", top_k=5)
        self.assertEqual(summary["confirmed_days"], [])
        self.assertEqual(summary["pending_days"], ["2018-07-03", "2018-07-04"])
        self.assertEqual(summary["transactions"], 0)
        self.assertIsNone(summary["recall_at_k"])
        self.assertIsNone(summary["precision_at_k"])
        self.assertTrue(daily.empty)

    def test_invalid_inputs_are_rejected(self):
        with self.assertRaises(ValueError):
            confirmed_report(self.scores, self.confirmations, "2018-07-11 12:00", top_k=5)
        with self.assertRaises(ValueError):
            confirmed_report(pd.concat([self.scores, self.scores.iloc[:1]]), self.confirmations, self.as_of)
        unknown_alert = pd.DataFrame({"TRANSACTION_ID": [999]})
        with self.assertRaises(ValueError):
            confirmed_report(self.scores, self.confirmations, self.as_of, alerts=unknown_alert)


class _AmountScorer:
    features = ("TX_AMOUNT",)
    model_version = "dummy-amount"

    def score(self, feature_dict):
        return {"score": float(feature_dict["TX_AMOUNT"]) / 1000.0, "model_version": self.model_version}


class ConfirmedReportFromReplayFilesTests(unittest.TestCase):
    def test_reads_score_log_and_alerts_written_by_the_replay(self):
        params = yaml.safe_load(Path("params.yaml").read_text())
        transactions = pd.DataFrame({
            "TRANSACTION_ID": [10, 20, 30],
            "CUSTOMER_ID": [1, 2, 3],
            "TERMINAL_ID": [10, 20, 30],
            "TX_DATETIME": pd.to_datetime(["2018-07-03 08:00", "2018-07-03 09:00", "2018-07-03 10:00"], utc=True),
            "TX_AMOUNT": [100.0, 250.0, 120.0],
            "TX_FRAUD": [0, 1, 1],
        })
        payments, confirmations = build_confirmations_table(transactions, delay_days=7)
        with tempfile.TemporaryDirectory() as tmpdir:
            result = run_replay_day(payments, confirmations, "2018-07-03", params, strategy="fixed", run_id="t", output_dir=tmpdir, scorer=_AmountScorer())
            alerts_path = Path(tmpdir) / "alerts.csv"
            generate_daily_alerts(result["log_path"], top_k=1, alerts_output_path=alerts_path)

            pending, _ = confirmed_report_from_files(result["log_path"], confirmations, "2018-07-09T00:00:00Z", alerts_path=alerts_path, top_k=1)
            self.assertEqual(pending["pending_days"], ["2018-07-03"])

            summary, _ = confirmed_report_from_files(result["log_path"], confirmations, "2018-07-11T00:00:00Z", alerts_path=alerts_path, top_k=1)
            self.assertEqual(summary["confirmed_days"], ["2018-07-03"])
            self.assertEqual(summary["alerts"], 1)
            self.assertEqual(summary["detected_frauds"], 1)
            self.assertAlmostEqual(summary["recall_at_k"], 0.5)
            self.assertAlmostEqual(summary["precision_at_k"], 1.0)

            missing_alerts = Path(tmpdir) / "missing_alerts.csv"
            with self.assertRaises(FileNotFoundError):
                confirmed_report_from_files(result["log_path"], confirmations, "2018-07-11T00:00:00Z", alerts_path=missing_alerts, top_k=1)


if __name__ == "__main__":
    unittest.main()
