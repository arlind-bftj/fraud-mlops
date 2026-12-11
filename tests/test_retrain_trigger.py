from pathlib import Path
import unittest

import pandas as pd

from fraud_detection.confirmed import confirmed_report
from fraud_detection.contracts import build_confirmations_table
from fraud_detection.retrain_trigger import compute_reference_recall, evaluate_retrain_trigger
from fraud_detection.scoring import DEFAULT_MODEL_PATH, compute_file_sha256

BASELINE_SHA256 = "cd962613661d0c86b77489a60a3b99674048b3b8885d8d91989214de25cecacd"
VALIDATION_PATH = Path("data/prepared/validation.pkl")


def _daily_rows(start_day, frauds_per_day, detected_per_day):
    days = pd.date_range(start_day, periods=len(frauds_per_day), freq="D", tz="UTC")
    return pd.DataFrame({
        "day": days,
        "frauds": list(frauds_per_day),
        "detected_frauds": list(detected_per_day),
    })


class RetrainTriggerTests(unittest.TestCase):
    def test_ref_75_vs_69_triggers(self):
        daily = _daily_rows("2018-07-03", [10, 10, 20, 15, 15, 15, 15], [7, 7, 14, 10, 10, 11, 10])
        decision = evaluate_retrain_trigger(0.75, daily)

        self.assertTrue(decision["should_retrain"])
        self.assertEqual(decision["reason"], "recall_drop")
        self.assertAlmostEqual(decision["reference_recall"], 0.75)
        self.assertAlmostEqual(decision["recall_7d"], 0.69)
        self.assertAlmostEqual(decision["recall_drop"], 0.06)
        self.assertEqual(decision["window_start"], "2018-07-03")
        self.assertEqual(decision["window_end"], "2018-07-09")
        self.assertEqual(decision["window_frauds"], 100)
        self.assertEqual(decision["window_detected_frauds"], 69)

    def test_ref_75_vs_72_waits(self):
        daily = _daily_rows("2018-07-03", [10, 10, 20, 15, 15, 15, 15], [7, 7, 15, 11, 11, 11, 10])
        decision = evaluate_retrain_trigger(0.75, daily)

        self.assertFalse(decision["should_retrain"])
        self.assertEqual(decision["reason"], "within_threshold")
        self.assertAlmostEqual(decision["recall_7d"], 0.72)
        self.assertAlmostEqual(decision["recall_drop"], 0.03)

    def test_exact_five_point_boundary_waits(self):
        exact = _daily_rows("2018-07-03", [10, 10, 20, 15, 15, 15, 15], [7, 7, 14, 11, 10, 11, 10])
        decision_exact = evaluate_retrain_trigger(0.75, exact)

        self.assertFalse(decision_exact["should_retrain"])
        self.assertEqual(decision_exact["reason"], "within_threshold")
        self.assertAlmostEqual(decision_exact["recall_7d"], 0.70)
        self.assertAlmostEqual(decision_exact["recall_drop"], 0.05)

        just_below = _daily_rows("2018-07-03", [100, 100, 200, 150, 150, 150, 150], [70, 70, 140, 105, 105, 105, 104])
        decision_below = evaluate_retrain_trigger(0.75, just_below)
        self.assertTrue(decision_below["should_retrain"])
        self.assertEqual(decision_below["reason"], "recall_drop")
        self.assertAlmostEqual(decision_below["recall_7d"], 0.699)

    def test_fewer_than_seven_confirmed_days_waits(self):
        empty_daily = pd.DataFrame(columns=["day", "frauds", "detected_frauds"])
        decision_empty = evaluate_retrain_trigger(0.75, empty_daily)
        self.assertFalse(decision_empty["should_retrain"])
        self.assertEqual(decision_empty["reason"], "insufficient_confirmed_days")
        self.assertIsNone(decision_empty["recall_7d"])
        self.assertIsNone(decision_empty["recall_drop"])
        self.assertEqual(decision_empty["confirmed_days_available"], 0)

        six_days = _daily_rows("2018-07-03", [10, 10, 10, 10, 10, 10], [0, 0, 0, 0, 0, 0])
        decision_six = evaluate_retrain_trigger(0.75, six_days)
        self.assertFalse(decision_six["should_retrain"])
        self.assertEqual(decision_six["reason"], "insufficient_confirmed_days")
        self.assertIsNone(decision_six["recall_7d"])
        self.assertIsNone(decision_six["recall_drop"])
        self.assertEqual(decision_six["confirmed_days_available"], 6)

    def test_zero_frauds_in_window_waits(self):
        daily = _daily_rows("2018-07-03", [0, 0, 0, 0, 0, 0, 0], [0, 0, 0, 0, 0, 0, 0])
        decision = evaluate_retrain_trigger(0.75, daily)

        self.assertFalse(decision["should_retrain"])
        self.assertEqual(decision["reason"], "no_fraud_in_window")
        self.assertIsNone(decision["recall_7d"])
        self.assertIsNone(decision["recall_drop"])
        self.assertEqual(decision["window_frauds"], 0)
        self.assertEqual(decision["window_detected_frauds"], 0)

    def test_cooldown_blocks_until_seven_confirmed_days_then_retriggers(self):
        # 13 jours confirmes dont 6 depuis le dernier reentrainement du 10 juillet
        frauds = [10] * 13
        detected = [5] * 13
        daily_13 = _daily_rows("2018-07-03", frauds, detected)

        blocked = evaluate_retrain_trigger(
            0.75,
            daily_13,
            last_retrain_date="2018-07-10",
            last_retrain_id="alert-20180710",
        )
        self.assertFalse(blocked["should_retrain"])
        self.assertEqual(blocked["reason"], "cooldown_active")
        self.assertEqual(blocked["confirmed_days_since_retrain"], 6)
        self.assertEqual(blocked["last_retrain_date"], "2018-07-10")
        self.assertEqual(blocked["last_retrain_id"], "alert-20180710")
        self.assertIsNone(blocked["recall_7d"])

        # avec le 16 juillet confirme (7 jours pour le modele recent), la baisse persistante redeclenche
        daily_14_bad = _daily_rows("2018-07-03", [10] * 7 + [10, 10, 20, 15, 15, 15, 15], [7] * 7 + [6, 6, 13, 10, 10, 10, 10])
        retriggered = evaluate_retrain_trigger(
            0.75,
            daily_14_bad,
            last_retrain_date="2018-07-10",
            last_retrain_id="alert-20180710",
        )
        self.assertTrue(retriggered["should_retrain"])
        self.assertEqual(retriggered["reason"], "recall_drop")
        self.assertEqual(retriggered["confirmed_days_since_retrain"], 7)
        self.assertEqual(retriggered["window_start"], "2018-07-10")
        self.assertEqual(retriggered["window_end"], "2018-07-16")
        self.assertAlmostEqual(retriggered["recall_7d"], 0.65)

        # si le nouveau modele retrouve 74 %, aucun reentrainement n'est relance
        daily_14_recovered = _daily_rows("2018-07-03", [10] * 7 + [10, 10, 20, 15, 15, 15, 15], [5] * 7 + [7, 7, 15, 11, 11, 12, 11])
        recovered = evaluate_retrain_trigger(
            0.75,
            daily_14_recovered,
            last_retrain_date="2018-07-10",
            last_retrain_id="alert-20180710",
        )
        self.assertFalse(recovered["should_retrain"])
        self.assertEqual(recovered["reason"], "within_threshold")
        self.assertAlmostEqual(recovered["recall_7d"], 0.74)

    def test_integrates_with_confirmed_report_and_aggregates_frauds(self):
        # 7 jours confirmes avec nombres de fraudes inegaux + 1 jour en attente
        rows = []
        tx_id = 1
        # jour 1 : 90 fraudes, 63 detectees ; jours 2..7 : 2 fraudes par jour, 1 detectee chacun -> global 69/102 = 0.6765
        daily_spec = [(90, 63)] + [(2, 1)] * 6 + [(5, 0)]
        for offset, (frauds, detected) in enumerate(daily_spec):
            day = pd.Timestamp("2018-07-03", tz="UTC") + pd.Timedelta(days=offset)
            for idx in range(frauds + 100):
                is_fraud = 1 if idx < frauds else 0
                is_top = idx < detected or (idx >= frauds and idx < frauds + (100 - detected))
                rows.append({
                    "TRANSACTION_ID": tx_id,
                    "TX_DATETIME": day + pd.Timedelta(minutes=idx + 1),
                    "score": 0.9 - idx * 0.001 if is_top else 0.1 - idx * 0.0001,
                    "TX_FRAUD": is_fraud,
                })
                tx_id += 1

        payments = pd.DataFrame(rows)
        _, confirmations = build_confirmations_table(payments, delay_days=7)
        # le 16 juillet a 23h, les jours 3..9 juillet sont confirmes et le 10 juillet reste en attente
        as_of = pd.Timestamp("2018-07-16 23:00:00", tz="UTC")
        summary, daily = confirmed_report(payments[["TRANSACTION_ID", "TX_DATETIME", "score"]], confirmations, as_of=as_of, top_k=100)

        self.assertEqual(len(summary["confirmed_days"]), 7)
        self.assertEqual(summary["pending_days"], ["2018-07-10"])

        decision = evaluate_retrain_trigger(0.75, daily)
        self.assertTrue(decision["should_retrain"])
        self.assertEqual(decision["reason"], "recall_drop")
        self.assertAlmostEqual(decision["recall_7d"], summary["recall_at_k"])
        self.assertEqual(decision["window_frauds"], 102)
        self.assertEqual(decision["window_detected_frauds"], 69)

    def test_invalid_inputs_raise_value_error(self):
        valid_daily = _daily_rows("2018-07-03", [10] * 7, [7] * 7)
        for bad in [-0.1, 1.1, float("nan"), True, "0.75"]:
            with self.assertRaises(ValueError):
                evaluate_retrain_trigger(bad, valid_daily)

        with self.assertRaises(ValueError):
            evaluate_retrain_trigger(0.75, pd.DataFrame({"day": ["2018-07-03"]}))

        dup = pd.concat([valid_daily.iloc[:1], valid_daily.iloc[:1]], ignore_index=True)
        with self.assertRaises(ValueError):
            evaluate_retrain_trigger(0.75, dup)

        inconsistent = valid_daily.copy()
        inconsistent.loc[0, "detected_frauds"] = 11
        with self.assertRaises(ValueError):
            evaluate_retrain_trigger(0.75, inconsistent)

    @unittest.skipUnless(VALIDATION_PATH.exists() and DEFAULT_MODEL_PATH.exists(), "prepared validation data required")
    def test_baseline_validation_reference_recall_and_sha256(self):
        self.assertEqual(compute_file_sha256(DEFAULT_MODEL_PATH), BASELINE_SHA256)
        ref = compute_reference_recall(model=DEFAULT_MODEL_PATH, validation_path=VALIDATION_PATH, top_k=100)

        self.assertEqual(ref["model_version"], BASELINE_SHA256)
        self.assertEqual(ref["validation_start"], "2018-06-05")
        self.assertEqual(ref["validation_end"], "2018-06-11")
        self.assertEqual(ref["days"], 7)
        self.assertEqual(ref["frauds"], 557)
        self.assertEqual(ref["detected_frauds"], 423)
        self.assertAlmostEqual(ref["reference_recall"], 423 / 557)


if __name__ == "__main__":
    unittest.main()
