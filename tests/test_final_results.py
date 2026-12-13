import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest

from fraud_detection.final_replay import load_protocol
from fraud_detection.final_results import evaluate_targets, main, results_markdown

PROTOCOL = load_protocol()


def summary(detected, recall, trained, rejected=0, seconds=0.0):
    return {"transactions": 1000, "frauds": 100, "alerts": 700, "detected_frauds": detected, "recall_at_k": recall, "precision_at_k": detected / 700,
            "average_precision": 0.5, "candidates_trained": trained, "candidates_accepted": trained - rejected, "candidates_rejected": rejected, "total_fit_seconds": seconds}


def manifest(weekly, alert):
    return {
        "run_id": "final-comparison-1-1", "mode": "comparison", "commit": "a" * 40, "protocol_version": 1, "protocol_sha256": PROTOCOL["_sha256"],
        "payments_check": {"payments": 1000, "days": 70, "first_day": "2018-07-17", "last_day": "2018-09-24", "transaction_ids_sha256": "b" * 64},
        "strategies": {"fixed": {"summary": summary(70, 0.70, 0)}, "weekly": {"summary": weekly}, "alert": {"summary": alert}},
    }


class TargetTests(unittest.TestCase):
    def test_ticket_example_gives_76_percent_and_5_attempts(self):
        evaluation = evaluate_targets(manifest(summary(80, 0.80, 10), summary(76, 0.76, 5)), PROTOCOL)
        recall, trained = evaluation["targets"]
        self.assertAlmostEqual(recall["target"], 0.76)
        self.assertEqual(trained["target"], 5)
        self.assertTrue(recall["met"])
        self.assertTrue(trained["met"])
        self.assertTrue(evaluation["objective_met"])

    def test_each_target_has_its_own_verdict(self):
        evaluation = evaluate_targets(manifest(summary(80, 0.80, 10), summary(75, 0.75, 6)), PROTOCOL)
        recall, trained = evaluation["targets"]
        self.assertFalse(recall["met"])
        self.assertFalse(trained["met"])
        self.assertFalse(evaluation["objective_met"])

    def test_zero_denominators_are_explained(self):
        evaluation = evaluate_targets(manifest(summary(0, 0.0, 0), summary(0, 0.0, 0)), PROTOCOL)
        recall, trained = evaluation["targets"]
        self.assertIsNone(recall["met"])
        self.assertIsNone(trained["met"])
        self.assertIn("rappel hebdomadaire vaut 0", recall["note"])
        self.assertIn("aucun candidat", trained["note"])
        self.assertIsNone(evaluation["objective_met"])
        markdown, _ = results_markdown(manifest(summary(0, 0.0, 0), summary(0, 0.0, 0)), PROTOCOL)
        self.assertIn("non calculable", markdown)


class ResultsPageTests(unittest.TestCase):
    def test_page_has_three_rows_sources_period_and_verdicts(self):
        markdown, _ = results_markdown(manifest(summary(80, 0.80, 10, rejected=6, seconds=343.1), summary(76, 0.76, 0)), PROTOCOL)
        rows = [line for line in markdown.splitlines() if line.startswith(("| Fixe", "| Hebdomadaire", "| Sur alerte"))]
        self.assertEqual(len(rows), 3)
        self.assertIn("| 10 | 6 | 343 s (5 min 43 s) |", markdown)
        self.assertIn("du 2018-07-17 au 2018-09-24 (70 jours)", markdown)
        self.assertIn("final-comparison-1-1", markdown)
        self.assertIn("au moins 76,00 %", markdown)
        self.assertEqual(markdown.count("| atteint |"), 2)

    def test_command_writes_the_page_and_refuses_another_protocol(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "manifest.json"
            path.write_text(json.dumps(manifest(summary(80, 0.80, 10), summary(76, 0.76, 0))), encoding="utf-8")
            output = Path(tmpdir) / "resultats.md"
            with contextlib.redirect_stdout(io.StringIO()):
                main(["--manifest", str(path), "--output", str(output)])
            self.assertIn("Objectif SMART 3 sur les 10 semaines finales : atteint", output.read_text(encoding="utf-8"))

            other = manifest(summary(80, 0.80, 10), summary(76, 0.76, 0))
            other["protocol_sha256"] = "0" * 64
            path.write_text(json.dumps(other), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "protocole figé"):
                main(["--manifest", str(path), "--output", str(output)])


if __name__ == "__main__":
    unittest.main()
