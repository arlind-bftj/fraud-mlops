import unittest

import numpy as np
import pandas as pd

from fraud_detection.metrics import evaluate


class MetricsTests(unittest.TestCase):
    def setUp(self):
        self.data = pd.DataFrame({"TX_DATETIME": pd.to_datetime(["2018-06-19", "2018-06-19", "2018-06-19", "2018-06-20", "2018-06-20"], utc=True), "TRANSACTION_ID": [1, 2, 3, 4, 5], "TX_FRAUD": [1, 0, 1, 0, 1]})
        self.scores = [0.9, 0.8, 0.7, 0.6, 0.5]

    def test_daily_budget_and_pooled_metrics(self):
        summary, daily = evaluate(self.data, self.scores, 1)
        self.assertEqual(summary["transactions"], 5)
        self.assertEqual(summary["frauds"], 3)
        self.assertEqual(summary["alerts"], 2)
        self.assertEqual(summary["detected_frauds"], 1)
        self.assertAlmostEqual(summary["recall_at_k"], 1 / 3)
        self.assertAlmostEqual(summary["precision_at_k"], 1 / 2)
        self.assertAlmostEqual(summary["average_precision"], (1 + 2 / 3 + 3 / 5) / 3)
        self.assertEqual(daily["recall_at_k"].tolist(), [0.5, 0.0])

    def test_budget_larger_than_daily_volume(self):
        summary, daily = evaluate(self.data, self.scores, 100)
        self.assertEqual(summary["alerts"], 5)
        self.assertEqual(summary["recall_at_k"], 1.0)
        self.assertEqual(summary["precision_at_k"], 0.6)
        self.assertEqual(daily["alerts"].tolist(), [3, 2])

    def test_no_fraud_is_undefined_recall(self):
        self.data["TX_FRAUD"] = 0
        summary, daily = evaluate(self.data, self.scores, 1)
        self.assertIsNone(summary["recall_at_k"])
        self.assertIsNone(summary["average_precision"])
        self.assertEqual(summary["precision_at_k"], 0.0)
        self.assertTrue(daily["recall_at_k"].isna().all())

    def test_equal_scores_use_transaction_id(self):
        summary, daily = evaluate(self.data.iloc[::-1], [0.5] * 5, 1)
        self.assertEqual(summary["detected_frauds"], 1)
        self.assertEqual(daily["detected_frauds"].tolist(), [1, 0])

    def test_invalid_inputs_are_rejected(self):
        for top_k in (0, -1, 1.5, True):
            with self.subTest(top_k=top_k), self.assertRaises(ValueError):
                evaluate(self.data, self.scores, top_k)
        for scores in ([0.1], [np.nan] * 5, [np.inf] * 5, [[0.1]] * 5):
            with self.subTest(scores=scores), self.assertRaises(ValueError):
                evaluate(self.data, scores, 1)
        with self.assertRaises(ValueError):
            evaluate(self.data.iloc[:0], [], 1)
        self.data.loc[0, "TX_FRAUD"] = 2
        with self.assertRaises(ValueError):
            evaluate(self.data, self.scores, 1)


if __name__ == "__main__":
    unittest.main()
