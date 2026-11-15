import unittest

import numpy as np
import pandas as pd

from fraud_detection.prepare import make_features, terminal_features
from fraud_detection.train import build_feature_sets


class TerminalFeatureTests(unittest.TestCase):
    def setUp(self):
        self.data = pd.DataFrame({
            "TRANSACTION_ID": [1, 2, 3, 4, 5, 6],
            "TERMINAL_ID": [10, 10, 10, 10, 10, 20],
            "CUSTOMER_ID": [1, 1, 1, 1, 1, 2],
            "TX_DATETIME": pd.to_datetime(["2018-04-01", "2018-04-02", "2018-04-07 23:59:59", "2018-04-08", "2018-04-09", "2018-04-09"], format="mixed", utc=True),
            "TX_AMOUNT": [10, 20, 30, 40, 50, 60],
            "TX_FRAUD": [1, 0, 1, 1, 0, 1],
        })

    def test_labels_arrive_after_seven_days_and_terminals_are_separate(self):
        features = terminal_features(self.data, [1, 7], 7)
        self.assertEqual(features.loc[2, "terminal_risk_7d"], 0)
        self.assertEqual(features.loc[3, "terminal_risk_7d"], 1)
        self.assertEqual(features.loc[4, "terminal_count_7d"], 2)
        self.assertEqual(features.loc[4, "terminal_risk_7d"], 0.5)
        self.assertEqual(features.loc[4, "terminal_risk_1d"], 0)
        self.assertEqual(features.loc[5, "terminal_count_7d"], 0)

    def test_unavailable_labels_cannot_change_features(self):
        before = terminal_features(self.data, [1, 7], 7)
        changed = self.data.copy()
        changed.loc[2:, "TX_FRAUD"] = 1 - changed.loc[2:, "TX_FRAUD"]
        after = terminal_features(changed, [1, 7], 7)
        pd.testing.assert_frame_equal(before, after)
        shuffled = terminal_features(self.data.iloc[::-1], [1, 7], 7)
        pd.testing.assert_frame_equal(before, shuffled.reindex(before.index))

    def test_zero_delay_is_rejected(self):
        with self.assertRaises(ValueError):
            terminal_features(self.data, [7], 0)

    def test_ratios_and_feature_sets_use_only_allowed_information(self):
        features = make_features(self.data, [1, 7], [1, 7], 7, True)
        self.assertEqual(features.loc[0, "amount_ratio_7d"], 0)
        self.assertEqual(features.loc[1, "amount_ratio_7d"], 2)
        self.assertTrue(np.isfinite(features.to_numpy()).all())
        groups = build_feature_sets(list(features))
        self.assertEqual(len(groups["customer"]), 7)
        self.assertEqual(len(groups["terminal"]), 11)
        self.assertEqual(len(groups["ratios"]), 9)
        self.assertEqual(set(groups["terminal_ratios"]), set(features.columns))
        for columns in groups.values():
            self.assertTrue(set(columns).isdisjoint(["TX_FRAUD", "TERMINAL_ID", "CUSTOMER_ID", "TRANSACTION_ID"]))


if __name__ == "__main__":
    unittest.main()
