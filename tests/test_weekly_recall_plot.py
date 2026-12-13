import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

import matplotlib
import pandas as pd

from fraud_detection.final_replay import load_protocol
from fraud_detection.weekly_recall_plot import aggregate_weekly_recall, extract_retraining_attempts, main, plot_weekly_recall

PROTOCOL = load_protocol()


def _synthetic_daily(rows):
    return pd.DataFrame(rows, columns=["day", "transactions", "frauds", "alerts", "detected_frauds", "recall_at_k", "precision_at_k", "model_version"])


def _write_jsonl(path, entries):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(entry) + "\n" for entry in entries), encoding="utf-8")


class WeeklyRecallAggregationTests(unittest.TestCase):
    def test_weekly_recall_aggregates_counts_not_mean_of_daily_recalls(self):
        # jour 1 = 100 % (1/1) et jour 2 = 0 % (0/9) -> moyenne des jours = 0.5 mais rappel agrege = 0.1
        daily = _synthetic_daily([
            ("2018-07-17", 100, 1, 100, 1, 1.0, 0.01, "m0"),
            ("2018-07-18", 100, 9, 100, 0, 0.0, 0.00, "m0"),
            ("2018-07-24", 100, 4, 100, 3, 0.75, 0.03, "m0"),
        ])

        weekly = aggregate_weekly_recall(daily, "2018-07-17", n_weeks=2)

        self.assertEqual(list(weekly["week_label"]), ["S1", "S2"])
        self.assertEqual(int(weekly.loc[0, "frauds"]), 10)
        self.assertEqual(int(weekly.loc[0, "detected_frauds"]), 1)
        self.assertAlmostEqual(float(weekly.loc[0, "recall_at_k"]), 0.1)
        self.assertAlmostEqual(float(weekly.loc[1, "recall_at_k"]), 0.75)

    def test_zero_fraud_week_produces_nan_and_plots_cleanly(self):
        daily = _synthetic_daily([
            ("2018-07-17", 100, 4, 100, 3, 0.75, 0.03, "m0"),
            ("2018-07-24", 100, 0, 100, 0, float("nan"), 0.0, "m0"),
        ])

        weekly = aggregate_weekly_recall(daily, "2018-07-17", n_weeks=3)

        self.assertAlmostEqual(float(weekly.loc[0, "recall_at_k"]), 0.75)
        self.assertTrue(pd.isna(weekly.loc[1, "recall_at_k"]))
        self.assertTrue(pd.isna(weekly.loc[2, "recall_at_k"]))

        weekly_by_strategy = {"fixed": weekly, "weekly": weekly, "alert": weekly}
        attempts_by_strategy = {"fixed": [], "weekly": [], "alert": []}
        with tempfile.TemporaryDirectory() as tmpdir:
            png_path = Path(tmpdir) / "zero_fraud.png"
            plot_weekly_recall(weekly_by_strategy, attempts_by_strategy, png_path, "2018-07-17", "2018-08-07", top_k=100)
            self.assertTrue(png_path.is_file())
            self.assertGreater(png_path.stat().st_size, 0)


class RetrainingAttemptExtractionTests(unittest.TestCase):
    def test_extract_retraining_attempts_by_strategy(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            fixed_path = root / "fixed.jsonl"
            fixed_path.write_text("", encoding="utf-8")

            weekly_path = root / "weekly.jsonl"
            _write_jsonl(weekly_path, [
                {"strategy": "weekly", "scheduled_date": "2018-07-17", "trained": False, "accepted": False, "decision": "skipped"},
                {"strategy": "weekly", "scheduled_date": "2018-07-24", "trained": True, "accepted": False, "decision": "rejected"},
                {"strategy": "weekly", "scheduled_date": "2018-07-31", "trained": True, "accepted": True, "decision": "accepted"},
            ])

            alert_path = root / "alert.jsonl"
            _write_jsonl(alert_path, [
                {"strategy": "alert", "decision_date": "2018-07-17", "trained": False, "accepted": False, "decision": "not_triggered"},
                {"strategy": "alert", "decision_date": "2018-07-20", "trained": True, "accepted": True, "decision": "accepted"},
                {"strategy": "alert", "decision_date": "2018-07-28", "trained": True, "accepted": False, "decision": "rejected"},
            ])

            self.assertEqual(extract_retraining_attempts(fixed_path, "2018-07-17", n_weeks=3, strategy="fixed"), [])

            weekly_attempts = extract_retraining_attempts(weekly_path, "2018-07-17", n_weeks=3)
            self.assertEqual([(item["date"], item["week_index"], item["accepted"]) for item in weekly_attempts], [
                ("2018-07-24", 2, False),
                ("2018-07-31", 3, True),
            ])

            alert_attempts = extract_retraining_attempts(alert_path, "2018-07-17", n_weeks=3)
            self.assertEqual(len(alert_attempts), 2)
            self.assertEqual(alert_attempts[0]["date"], "2018-07-20")
            self.assertEqual(alert_attempts[0]["week_index"], 1)
            self.assertAlmostEqual(alert_attempts[0]["x_pos"], 1.0 + 3.0 / 7.0)
            self.assertTrue(alert_attempts[0]["accepted"])
            self.assertEqual(alert_attempts[1]["date"], "2018-07-28")
            self.assertEqual(alert_attempts[1]["week_index"], 2)
            self.assertFalse(alert_attempts[1]["accepted"])


class WeeklyRecallPlotOutputTests(unittest.TestCase):
    def test_plot_creates_non_empty_png_and_svg_with_agg(self):
        self.assertEqual(matplotlib.get_backend().lower(), "agg")
        daily = _synthetic_daily([
            ("2018-07-17", 100, 10, 100, 7, 0.70, 0.07, "m0"),
            ("2018-07-24", 100, 10, 100, 8, 0.80, 0.08, "m1"),
            ("2018-07-31", 100, 10, 100, 6, 0.60, 0.06, "m1"),
        ])
        weekly = aggregate_weekly_recall(daily, "2018-07-17", n_weeks=3)
        weekly_by_strategy = {"fixed": weekly, "weekly": weekly, "alert": weekly}
        attempts_by_strategy = {
            "fixed": [],
            "weekly": [{"strategy": "weekly", "date": "2018-07-24", "day_offset": 7, "week_index": 2, "x_pos": 2.0, "accepted": True, "decision": "accepted"}],
            "alert": [{"strategy": "alert", "date": "2018-08-02", "day_offset": 16, "week_index": 3, "x_pos": 1.0 + 16.0 / 7.0, "accepted": False, "decision": "rejected"}],
        }

        with tempfile.TemporaryDirectory() as tmpdir:
            png_path = Path(tmpdir) / "out.png"
            svg_path = Path(tmpdir) / "out.svg"
            plot_weekly_recall(weekly_by_strategy, attempts_by_strategy, png_path, "2018-07-17", "2018-08-07", top_k=100, svg_path=svg_path)

            self.assertTrue(png_path.is_file())
            self.assertGreater(png_path.stat().st_size, 0)
            self.assertEqual(png_path.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
            self.assertTrue(svg_path.is_file())
            self.assertIn("<svg", svg_path.read_text(encoding="utf-8"))

    def test_cli_end_to_end_and_protocol_mismatch(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            for strategy in ("fixed", "weekly", "alert"):
                strat_dir = root / strategy
                strat_dir.mkdir(parents=True, exist_ok=True)
                _synthetic_daily([
                    ("2018-07-17", 100, 10, 100, 7, 0.70, 0.07, "m0"),
                    ("2018-07-24", 100, 10, 100, 8, 0.80, 0.08, "m0"),
                ]).to_csv(strat_dir / "daily.csv", index=False)
                if strategy == "weekly":
                    _write_jsonl(strat_dir / "decisions.jsonl", [
                        {"strategy": "weekly", "scheduled_date": "2018-07-17", "trained": True, "accepted": False, "decision": "rejected"},
                        {"strategy": "weekly", "scheduled_date": "2018-07-24", "trained": True, "accepted": True, "decision": "accepted"},
                    ])
                else:
                    (strat_dir / "decisions.jsonl").write_text("", encoding="utf-8")

            archive_dir = root / "archive"
            archive_dir.mkdir()
            manifest_path = archive_dir / "manifest.json"
            manifest_path.write_text(json.dumps({"protocol_sha256": PROTOCOL["_sha256"]}), encoding="utf-8")

            png_path = root / "fig.png"
            svg_path = root / "fig.svg"
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                exit_code = main([
                    "--run-dir", str(root),
                    "--n-weeks", "2",
                    "--start", "2018-07-17",
                    "--end", "2018-07-31",
                    "--output", str(png_path),
                    "--svg-output", str(svg_path),
                ])

            self.assertEqual(exit_code, 0)
            self.assertTrue(png_path.is_file())
            self.assertTrue(svg_path.is_file())
            self.assertIn("S1", stdout.getvalue())
            self.assertIn("S2", stdout.getvalue())

            manifest_path.write_text(json.dumps({"protocol_sha256": "0" * 64}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "protocole figé"):
                main(["--run-dir", str(root), "--n-weeks", "2", "--output", str(png_path)])


if __name__ == "__main__":
    unittest.main()
