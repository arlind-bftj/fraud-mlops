import contextlib
import copy
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import pandas as pd

from fraud_detection.final_archive import ArchiveCheckError, build_manifest, check_same_payments, manifest_markdown
from fraud_detection.final_replay import STRATEGIES, run_strategy
from fraud_detection.scoring import compute_file_sha256

from test_final_replay import PARAMS, PROTOCOL, build_model, make_history


class FinalArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.params = dict(PARAMS, top_k=4, random_forest={"n_estimators": 10, "max_depth": 5, "min_samples_leaf": 2, "n_jobs": 1})
        cls.tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls.tmp.name)
        raw = make_history()
        cls.model_path = tmp / "baseline.joblib"
        build_model(raw, cls.model_path, cls.params)
        cls.protocol = copy.deepcopy(PROTOCOL)
        cls.protocol["periods"]["verification"] = {"start": "2018-06-15", "end_excluded": "2018-06-29"}
        cls.protocol["alerts_per_day"] = 4
        cls.protocol["retraining"]["train_days"] = 14
        cls.protocol["strategies"]["alert"]["reference_recall"] = 0.95
        cls.protocol["initial_model"]["sha256"] = compute_file_sha256(cls.model_path)
        with contextlib.redirect_stdout(io.StringIO()):
            for strategy in STRATEGIES:
                run_strategy(cls.protocol, cls.params, strategy, "verification", "unit", output_dir=tmp / "out", model_path=cls.model_path, raw=raw)
        cls.run_root = tmp / "out" / "unit"

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def copy_run(self, tmpdir):
        target = Path(tmpdir) / "run"
        shutil.copytree(self.run_root, target)
        return target

    def test_manifest_records_payments_outputs_and_model_locations(self):
        manifest = build_manifest(self.run_root, "verification", "unit", self.protocol, self.model_path)
        check = manifest["payments_check"]
        self.assertEqual(check["payments"], 14 * 20)
        self.assertEqual(check["days"], 14)
        self.assertEqual((check["first_day"], check["last_day"]), ("2018-06-15", "2018-06-28"))
        prefix = "gs://mlops-baftiju-bucket/fraud-mlops/final-replay/verification/unit"
        self.assertEqual(manifest["protocol_location"], f"{prefix}/archive/final_replay.yaml")

        fixed = manifest["strategies"]["fixed"]
        self.assertEqual(fixed["outputs"], f"{prefix}/fixed/")
        self.assertEqual([model["location"] for model in fixed["models_used"]], [f"{prefix}/archive/models/{self.protocol['initial_model']['sha256']}.joblib"])

        weekly = manifest["strategies"]["weekly"]
        self.assertEqual(weekly["summary"]["candidates_trained"], 2)
        for model in weekly["models_used"][1:]:
            self.assertTrue(model["location"].startswith(f"{prefix}/weekly/candidates/"))
        self.assertIn("mêmes 280 paiements sur 14 jours", manifest_markdown(manifest))

    def test_different_payments_are_detected(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            run = self.copy_run(tmpdir)
            log_path = run / "alert" / "scores.csv"
            log = pd.read_csv(log_path)
            log.iloc[1:].to_csv(log_path, index=False)
            with self.assertRaisesRegex(ArchiveCheckError, "Les paiements diffèrent"):
                check_same_payments(run, self.protocol, "verification")

    def test_missing_day_is_detected(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            run = self.copy_run(tmpdir)
            log_path = run / "fixed" / "scores.csv"
            log = pd.read_csv(log_path)
            log.loc[~log["TX_DATETIME"].str.startswith("2018-06-20")].to_csv(log_path, index=False)
            with self.assertRaisesRegex(ArchiveCheckError, "ne couvre pas exactement la période"):
                check_same_payments(run, self.protocol, "verification")

    def test_a_used_model_without_file_is_detected(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            run = self.copy_run(tmpdir)
            report = json.loads((run / "weekly" / "report.json").read_text(encoding="utf-8"))
            report["daily_models"][-1]["model_version"] = "f" * 64
            (run / "weekly" / "report.json").write_text(json.dumps(report), encoding="utf-8")
            with self.assertRaisesRegex(ArchiveCheckError, "sans fichier archivé"):
                build_manifest(run, "verification", "unit", self.protocol, self.model_path)

    def test_other_protocol_or_initial_model_is_refused(self):
        other = dict(self.protocol, _sha256="0" * 64)
        with self.assertRaisesRegex(ArchiveCheckError, "protocole archivé"):
            build_manifest(self.run_root, "verification", "unit", other, self.model_path)
        with tempfile.TemporaryDirectory() as tmpdir:
            wrong = Path(tmpdir) / "other.joblib"
            wrong.write_bytes(b"other model")
            with self.assertRaisesRegex(ArchiveCheckError, "modèle de départ"):
                build_manifest(self.run_root, "verification", "unit", self.protocol, wrong)


if __name__ == "__main__":
    unittest.main()
