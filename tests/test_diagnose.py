import unittest

import pandas as pd

from fraud_detection.diagnose import label_errors
from fraud_detection.metrics import evaluate


class DiagnosisTests(unittest.TestCase):
    def test_daily_alerts_match_metrics_with_tied_scores(self):
        data = pd.DataFrame({"TRANSACTION_ID": [3, 2, 1, 5, 4], "TX_DATETIME": pd.to_datetime(["2018-06-19"] * 3 + ["2018-06-20"] * 2, utc=True), "TERMINAL_ID": [1] * 5, "TX_FRAUD": [0, 1, 1, 1, 0], "score": [0.2, 0.8, 0.8, 0.5, 0.5]})
        for top_k, expected in [(1, {1, 4}), (2, {1, 2, 4, 5})]:
            with self.subTest(top_k=top_k):
                labelled = label_errors(data, data, top_k, 7)
                summary, _ = evaluate(data, data["score"], top_k)
                alerts = labelled.loc[labelled["alert"]]
                self.assertEqual(set(alerts["TRANSACTION_ID"]), expected)
                self.assertEqual(len(alerts), summary["alerts"])
                self.assertEqual(int(alerts["TX_FRAUD"].sum()), summary["detected_frauds"])

    def test_confirmation_becomes_available_at_seven_days(self):
        history = pd.DataFrame({"TERMINAL_ID": [1], "TX_DATETIME": pd.to_datetime(["2018-06-01 12:00:00"], utc=True), "TX_FRAUD": [1]})
        data = pd.DataFrame({"TRANSACTION_ID": [1, 2, 3], "TERMINAL_ID": [1, 1, 1], "TX_DATETIME": pd.to_datetime(["2018-06-08 11:59:59", "2018-06-08 12:00:00", "2018-06-08 12:00:01"], utc=True), "score": [0.1, 0.2, 0.3]})
        labelled = label_errors(data, history, 1, 7)
        self.assertEqual(labelled["terminal_known"].tolist(), [False, True, True])

    def test_terminal_history_is_separate_and_same_day_fraud_is_hidden(self):
        history = pd.DataFrame({"TERMINAL_ID": [1, 2, 2, 3], "TX_DATETIME": pd.to_datetime(["2018-06-01", "2018-06-01", "2018-06-10", "2018-06-11"], utc=True), "TX_FRAUD": [1, 0, 1, 1]})
        data = pd.DataFrame({"TRANSACTION_ID": [1, 2, 3, 4], "TERMINAL_ID": [1, 2, 3, 4], "TX_DATETIME": pd.to_datetime(["2018-06-10 12:00:00"] * 4, utc=True), "score": [0.1, 0.2, 0.3, 0.4]})
        labelled = label_errors(data, history, 2, 7)
        self.assertEqual(labelled["terminal_known"].tolist(), [True, False, False, False])


if __name__ == "__main__":
    unittest.main()
