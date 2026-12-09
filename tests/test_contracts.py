import unittest
from datetime import datetime, timedelta, timezone

import pandas as pd

from fraud_detection.contracts import (
    available_confirmations,
    build_confirmations_table,
    label_is_available,
)


class LabelAvailabilityTests(unittest.TestCase):
    def setUp(self):
        self.event = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.available = self.event + timedelta(days=7)

    def test_label_remains_hidden_until_confirmation(self):
        self.assertFalse(label_is_available("tx-1", self.event, self.available, 1, self.available - timedelta(seconds=1)))
        self.assertTrue(label_is_available("tx-1", self.event, self.available, 1, self.available))
        self.assertTrue(label_is_available("tx-1", self.event, self.available, 1, self.available + timedelta(days=1)))

    def test_confirmation_before_transaction_is_rejected(self):
        with self.assertRaises(ValueError):
            label_is_available("tx-1", self.event, self.event - timedelta(days=1), 0, self.available)

    def test_invalid_labels_are_rejected(self):
        for value in (-1, 2, "1", True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                label_is_available("tx-1", self.event, self.available, value, self.available)

    def test_ambiguous_dates_are_rejected(self):
        with self.assertRaises(ValueError):
            label_is_available("tx-1", self.event.replace(tzinfo=None), self.available, 0, self.available)


class ConfirmationDelayTests(unittest.TestCase):
    def setUp(self):
        self.transactions = pd.DataFrame({
            "TRANSACTION_ID": ["tx-old", "tx-july-1"],
            "TX_DATETIME": pd.to_datetime(
                ["2018-06-20 08:00:00", "2018-07-01 10:00:00"],
                utc=True,
            ),
            "CUSTOMER_ID": [10, 20],
            "TERMINAL_ID": [100, 200],
            "TX_AMOUNT": [50.0, 120.0],
            "TX_FRAUD": [0, 1],
        })

    def test_july_1_payment_hidden_at_9h59_and_available_at_10h00_on_july_8(self):
        payments_to_score, confirmations = build_confirmations_table(self.transactions, delay_days=7)

        # Les labels sont retirés de la table à scorer
        self.assertNotIn("TX_FRAUD", payments_to_score.columns)
        self.assertEqual(list(confirmations.columns), ["TRANSACTION_ID", "TX_FRAUD", "label_available_at"])

        # Le 8 juillet à 09h59 UTC : seul le paiement déjà confirmé (tx-old) est visible
        before_cutoff = available_confirmations(
            confirmations,
            datetime(2018, 7, 8, 9, 59, tzinfo=timezone.utc),
        )
        self.assertEqual(before_cutoff["TRANSACTION_ID"].tolist(), ["tx-old"])

        # Le 8 juillet à 10h00 UTC : le paiement du 1er juillet devient disponible
        at_cutoff = available_confirmations(
            confirmations,
            datetime(2018, 7, 8, 10, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(at_cutoff["TRANSACTION_ID"].tolist(), ["tx-old", "tx-july-1"])
        self.assertEqual(at_cutoff["TX_FRAUD"].tolist(), [0, 1])


if __name__ == "__main__":
    unittest.main()
