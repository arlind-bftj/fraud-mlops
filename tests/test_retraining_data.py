import json
from pathlib import Path
import tempfile
import unittest

import pandas as pd

from fraud_detection.contracts import build_confirmations_table
from fraud_detection.retraining_data import InsufficientHistoryError, retraining_split, save_split, stack_feature_tables


def payments(first_day="2018-07-01", last_day="2018-07-24"):
    # Deux paiements par jour, à 10 h et 22 h ; le paiement de 22 h est une fraude un jour sur deux
    rows = []
    for number, day in enumerate(pd.date_range(first_day, last_day, tz="UTC")):
        for hour in (10, 22):
            rows.append({
                "TRANSACTION_ID": number * 2 + (hour == 22),
                "TX_DATETIME": day + pd.Timedelta(hours=hour),
                "TX_AMOUNT": 10.0 + number,
                "TX_FRAUD": int(hour == 22 and number % 2 == 0),
            })
    return pd.DataFrame(rows)


def days(part):
    return sorted(part["TX_DATETIME"].dt.strftime("%Y-%m-%d").unique())


class RetrainingSplitTests(unittest.TestCase):
    def setUp(self):
        self.transactions = payments()
        self.features, self.confirmations = build_confirmations_table(self.transactions, delay_days=7)
        self.decision = "2018-07-25T00:00:00Z"

    def split(self, **kwargs):
        return retraining_split(self.features, self.confirmations, self.decision, train_days=7, **kwargs)

    def test_dates_in_each_set_for_a_decision_day(self):
        split = self.split()
        # Le 18 juillet à 10 h n'est confirmé que le 25 à 10 h : le dernier jour complet est le 17
        self.assertEqual(days(split.validation), [f"2018-07-{day:02d}" for day in range(11, 18)])
        self.assertEqual(days(split.train), [f"2018-07-{day:02d}" for day in range(4, 11)])
        self.assertEqual(split.info["train_start"], "2018-07-04")
        self.assertEqual(split.info["train_end"], "2018-07-10")
        self.assertEqual(split.info["validation_start"], "2018-07-11")
        self.assertEqual(split.info["validation_end"], "2018-07-17")
        self.assertEqual(split.info["train_payments"], 14)
        self.assertEqual(split.info["validation_payments"], 14)

    def test_unavailable_label_and_validation_payment_stay_out_of_training(self):
        split = self.split()
        pending = self.transactions.loc[self.transactions["TX_DATETIME"] == pd.Timestamp("2018-07-18 10:00", tz="UTC"), "TRANSACTION_ID"].item()
        reserved = self.transactions.loc[self.transactions["TX_DATETIME"] == pd.Timestamp("2018-07-11 10:00", tz="UTC"), "TRANSACTION_ID"].item()
        self.assertNotIn(pending, split.train["TRANSACTION_ID"].tolist())
        self.assertNotIn(pending, split.validation["TRANSACTION_ID"].tolist())
        self.assertNotIn(reserved, split.train["TRANSACTION_ID"].tolist())
        self.assertIn(reserved, split.validation["TRANSACTION_ID"].tolist())
        self.assertFalse(set(split.train["TRANSACTION_ID"]) & set(split.validation["TRANSACTION_ID"]))

    def test_labels_come_only_from_confirmations(self):
        # Un label présent par erreur dans les variables ne doit pas être utilisé
        leaked = self.features.assign(TX_FRAUD=1)
        split = retraining_split(leaked, self.confirmations, self.decision, train_days=7)
        expected = self.transactions.set_index("TRANSACTION_ID")["TX_FRAUD"]
        self.assertEqual(split.train["TX_FRAUD"].tolist(), expected.loc[split.train["TRANSACTION_ID"]].tolist())
        for column in ["TRANSACTION_ID", "TX_DATETIME", "TX_AMOUNT", "TX_FRAUD", "label_available_at"]:
            self.assertIn(column, split.train.columns)
        self.assertTrue((split.train["label_available_at"] <= pd.Timestamp(self.decision)).all())

    def test_insufficient_history_gives_a_clear_error(self):
        with self.assertRaisesRegex(InsufficientHistoryError, "Historique insuffisant"):
            retraining_split(self.features, self.confirmations, self.decision, train_days=28)
        with self.assertRaises(InsufficientHistoryError):
            retraining_split(self.features, self.confirmations, "2018-07-05T00:00:00Z", train_days=7)

    def test_a_set_without_fraud_is_rejected(self):
        no_fraud = self.transactions.assign(TX_FRAUD=0)
        features, confirmations = build_confirmations_table(no_fraud, delay_days=7)
        with self.assertRaisesRegex(InsufficientHistoryError, "fraudes"):
            retraining_split(features, confirmations, self.decision, train_days=7)

    def test_naive_decision_time_is_rejected(self):
        with self.assertRaises(ValueError):
            retraining_split(self.features, self.confirmations, "2018-07-25 00:00", train_days=7)

    def test_prepared_history_and_replayed_days_are_stacked(self):
        before = self.features.loc[self.features["TX_DATETIME"] < pd.Timestamp("2018-07-10", tz="UTC")]
        replayed = self.features.loc[self.features["TX_DATETIME"] >= pd.Timestamp("2018-07-10", tz="UTC")]
        stacked = stack_feature_tables(before, replayed)
        split = retraining_split(stacked, self.confirmations, self.decision, train_days=7)
        self.assertEqual(split.info["train_start"], "2018-07-04")
        with self.assertRaises(ValueError):
            stack_feature_tables(before, before)

    def test_files_are_saved_with_their_dates(self):
        split = self.split()
        with tempfile.TemporaryDirectory() as tmpdir:
            folder = save_split(split, tmpdir)
            saved = json.loads((Path(folder) / "split.json").read_text())
            self.assertEqual(saved["validation_start"], "2018-07-11")
            train = pd.read_pickle(Path(folder) / "train.pkl")
            self.assertEqual(days(train), days(split.train))


if __name__ == "__main__":
    unittest.main()
