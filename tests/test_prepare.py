from pathlib import Path
import unittest

import pandas as pd
import yaml
from fraud_detection.prepare import get_replay_period, make_features, split_data
class FeatureTests(unittest.TestCase):
    def setUp(self):
        self.data = pd.DataFrame({
            "TRANSACTION_ID": [1, 2, 3, 4, 5, 6],
            "CUSTOMER_ID": [1, 2, 1, 1, 1, 2],
            "TX_DATETIME": pd.to_datetime(["2018-04-01", "2018-04-01", "2018-04-02", "2018-04-02", "2018-04-03", "2018-04-03"], utc=True),
            "TX_AMOUNT": [10, 100, 20, 30, 40, 200],
            "TX_FRAUD": [0, 0, 0, 1, 1, 0],
        })

    def test_history_excludes_current_and_simultaneous_transactions(self):
        features = make_features(self.data, [1, 7])
        self.assertEqual(features["customer_count_7d"].tolist(), [0, 0, 1, 1, 3, 1])
        self.assertEqual(features["customer_mean_7d"].tolist(), [0, 0, 10, 10, 20, 100])
        self.assertEqual(features.loc[4, "customer_count_1d"], 2)
        self.assertEqual(features.loc[4, "customer_mean_1d"], 25)
        self.assertEqual(features.loc[5, "customer_count_1d"], 0)

    def test_customer_histories_keep_original_row_order(self):
        original = make_features(self.data, [7])
        shuffled = self.data.iloc[[5, 1, 3, 0, 4, 2]]
        features = make_features(shuffled, [7])
        pd.testing.assert_frame_equal(features, original.loc[shuffled.index])

    def test_future_amounts_and_labels_do_not_change_past_features(self):
        original = make_features(self.data, [1, 7])
        changed = self.data.copy()
        changed.loc[4:, "TX_AMOUNT"] = 10000
        changed["TX_FRAUD"] = 1 - changed["TX_FRAUD"]
        features = make_features(changed, [1, 7])
        pd.testing.assert_frame_equal(features.loc[:3], original.loc[:3])
        self.assertNotIn("TX_FRAUD", features.columns)
        self.assertNotIn("CUSTOMER_ID", features.columns)
        self.assertNotIn("TRANSACTION_ID", features.columns)


class SplitTests(unittest.TestCase):
    def setUp(self):
        self.params = {"data_start": "2018-04-01", "train_start": "2018-05-01", "train_end": "2018-05-29", "validation_start": "2018-06-05", "validation_end": "2018-06-12", "test_start": "2018-06-19", "test_end": "2018-07-03", "label_delay_days": 7, "history_windows_days": [1, 7, 30]}
        self.data = pd.DataFrame({
            "TRANSACTION_ID": list(range(10)),
            "TX_DATETIME": pd.to_datetime(["2018-04-30 23:59:59", "2018-05-01 00:00:00", "2018-05-28 23:59:59", "2018-05-29 00:00:00", "2018-06-05 00:00:00", "2018-06-11 23:59:59", "2018-06-12 00:00:00", "2018-06-19 00:00:00", "2018-07-02 23:59:59", "2018-07-03 00:00:00"], utc=True),
            "TX_FRAUD": [0, 0, 1, 0, 0, 1, 0, 0, 1, 0],
        })

    def test_exact_period_edges_and_label_availability(self):
        splits = split_data(self.data, self.params)
        self.assertEqual(splits["train"]["TRANSACTION_ID"].tolist(), [1, 2])
        self.assertEqual(splits["validation"]["TRANSACTION_ID"].tolist(), [4, 5])
        self.assertEqual(splits["test"]["TRANSACTION_ID"].tolist(), [7, 8])
        delay = pd.Timedelta("7D")
        self.assertLess(splits["train"]["TX_DATETIME"].max() + delay, splits["validation"]["TX_DATETIME"].min())
        self.assertLess(splits["validation"]["TX_DATETIME"].max() + delay, splits["test"]["TX_DATETIME"].min())

    def test_short_label_gaps_are_rejected(self):
        for name, value in [("validation_start", "2018-06-04"), ("test_start", "2018-06-18")]:
            params = self.params.copy()
            params[name] = value
            with self.subTest(period=name), self.assertRaises(ValueError):
                split_data(self.data, params)

    def test_insufficient_history_is_rejected(self):
        self.params["data_start"] = "2018-04-02"
        with self.assertRaises(ValueError):
            split_data(self.data, self.params)
class ReplayConfigTests(unittest.TestCase):
    def setUp(self):
        self.params = yaml.safe_load(Path("params.yaml").read_text())

    def test_replay_periods_durations_and_edges(self):
        verif = get_replay_period(self.params, "verification")
        comp = get_replay_period(self.params, "comparison")

        self.assertEqual(verif["days"], 14)
        self.assertEqual(comp["days"], 70)
        self.assertEqual(verif["data_start"], pd.Timestamp("2018-04-01", tz="UTC"))
        self.assertEqual(comp["observation_end"], pd.Timestamp("2018-10-02", tz="UTC"))
        # Le dernier paiement scoré du rejeu final est avant le 25 septembre 00:00 UTC (donc le 24 au soir)
        self.assertEqual(comp["end"], pd.Timestamp("2018-09-25", tz="UTC"))

    def test_seminar_baseline_params_remain_available(self):
        for key in ["seed", "top_k", "label_delay_days", "data_start", "train_start", "train_end", "validation_start", "validation_end", "test_start", "test_end"]:
            self.assertIn(key, self.params)
        self.assertEqual(self.params["test_start"], "2018-07-03")
        self.assertEqual(self.params["test_end"], "2018-07-17")

if __name__ == "__main__":
    unittest.main()
