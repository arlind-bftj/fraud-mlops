import unittest
from datetime import datetime, timedelta, timezone

from fraud_detection.contracts import label_is_available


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


if __name__ == "__main__":
    unittest.main()
