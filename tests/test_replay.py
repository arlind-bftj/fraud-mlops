from pathlib import Path
import unittest

import pandas as pd
import yaml

from fraud_detection.contracts import build_confirmations_table
from fraud_detection.prepare import load_data
from fraud_detection.replay import replay_day_features


class ReplayDayFeaturesTests(unittest.TestCase):
    def setUp(self):
        self.params = yaml.safe_load(Path("params.yaml").read_text())
        self.transactions = pd.DataFrame({
            "TRANSACTION_ID": [1, 2, 3, 4],
            "CUSTOMER_ID": [10, 10, 99, 10],
            "TERMINAL_ID": [100, 100, 200, 100],
            "TX_DATETIME": pd.to_datetime(
                [
                    "2018-06-26 10:00:00",  # confirmé pile le 2018-07-03 à 10:00:00
                    "2018-07-02 15:00:00",  # historique client non encore confirmé
                    "2018-07-03 09:00:00",  # client 99 sans aucun historique
                    "2018-07-03 10:00:00",  # paiement le 3 juillet à 10:00:00 pile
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
        self.assertEqual(len(replayed.columns), 18)  # TRANSACTION_ID + TX_DATETIME + 16 variables

        # Client 99 sans historique : compteurs et moyennes à 0
        self.assertEqual(replayed.loc[0, "customer_count_7d"], 0)
        self.assertEqual(replayed.loc[0, "customer_mean_7d"], 0)
        self.assertEqual(replayed.loc[0, "terminal_count_7d"], 0)

        # Paiement #4 (2018-07-03 10:00) : voit la confirmation #1 arrivée pile à 10:00
        self.assertEqual(replayed.loc[1, "terminal_count_7d"], 1)
        self.assertEqual(replayed.loc[1, "terminal_risk_7d"], 1.0)

        # Modifier un label encore inconnu (#2 du 2 juillet ou #3/#4 du 3 juillet) ne change rien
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


if __name__ == "__main__":
    unittest.main()
