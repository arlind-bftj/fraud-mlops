import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

import joblib
import numpy as np
import pandas as pd
import yaml
from sklearn.ensemble import RandomForestClassifier

from fraud_detection.contracts import build_confirmations_table
from fraud_detection.retraining_data import retraining_split, save_split
from fraud_detection.scoring import FraudScorer, InvalidFeatureValueError, MissingFeaturesError, compute_file_sha256
from fraud_detection.train_candidate import train_candidate
from fraud_detection.validate_candidate import _score_payments, main, validate_candidate

PARAMS = yaml.safe_load(Path("params.yaml").read_text())
FEATURES = ["TX_AMOUNT", "customer_count_7d", "terminal_risk_7d"]


def make_payments(first_day="2018-07-03", last_day="2018-07-09", per_day=6, frauds_per_day=2):
    rows, tx_id = [], 1
    for day in pd.date_range(first_day, last_day, tz="UTC"):
        for idx in range(per_day):
            fraud = int(idx < frauds_per_day)
            rows.append({
                "TRANSACTION_ID": tx_id,
                "TX_DATETIME": day + pd.Timedelta(hours=8 + idx),
                "TX_AMOUNT": 200.0 - idx * 20.0 if fraud else 50.0 + idx,
                "customer_count_7d": 1 + idx,
                "terminal_risk_7d": 0.9 - idx * 0.1 if fraud else 0.1 * idx,
                "TX_FRAUD": fraud,
            })
            tx_id += 1
    return pd.DataFrame(rows)


class _StubScorer:
    def __init__(self, scores_by_id, version):
        self.scores_by_id, self.model_version = dict(scores_by_id), version
        self.features = ("TRANSACTION_ID", "TX_AMOUNT")
        self.seen_ids = []

    def score(self, feature_dict):
        tx_id = int(feature_dict["TRANSACTION_ID"])
        self.seen_ids.append(tx_id)
        return {"score": float(self.scores_by_id[tx_id]), "model_version": self.model_version}


class ValidateCandidateTests(unittest.TestCase):
    def setUp(self):
        self.validation, self.confirmations = build_confirmations_table(make_payments(), delay_days=7)
        self.decision = "2018-07-17T00:00:00Z"
        self.good = {r["TRANSACTION_ID"]: 0.95 if r["TX_AMOUNT"] >= 180.0 else 0.10 for _, r in self.validation.iterrows()}
        self.medium = {r["TRANSACTION_ID"]: (0.95 if r["TX_AMOUNT"] == 200.0 else (0.10 if r["TX_AMOUNT"] == 180.0 else 0.60)) for _, r in self.validation.iterrows()}
        self.bad = {r["TRANSACTION_ID"]: 0.05 if r["TX_AMOUNT"] >= 180.0 else 0.95 for _, r in self.validation.iterrows()}

    def test_candidate_accepted_when_recall_higher_or_equal(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = Path(tmpdir) / "journal.jsonl"
            higher = validate_candidate(_StubScorer(self.medium, "act-1"), _StubScorer(self.good, "cand-2"), self.validation, self.decision, confirmations=self.confirmations, top_k=2, strategy="weekly", candidate_id="c1", journal_path=journal)
            equal = validate_candidate(_StubScorer(self.medium, "act-1"), _StubScorer(self.medium, "cand-eq"), self.validation, self.decision, confirmations=self.confirmations, top_k=2, journal_path=journal)
            logged = [json.loads(line) for line in journal.read_text(encoding="utf-8").splitlines()]

        self.assertTrue(higher["accepted"] and equal["accepted"])
        self.assertEqual(higher["selected_model_version"], "cand-2")
        self.assertEqual(equal["selected_model_version"], "cand-eq")
        self.assertAlmostEqual(higher["active_recall_at_k"], 0.5)
        self.assertAlmostEqual(higher["candidate_recall_at_k"], 1.0)
        self.assertEqual([item["decision"] for item in logged], ["accepted", "accepted"])

    def test_candidate_rejected_when_recall_lower(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            journal = Path(tmpdir) / "journal.jsonl"
            res = validate_candidate(_StubScorer(self.good, "act-1"), _StubScorer(self.bad, "cand-bad"), self.validation, self.decision, confirmations=self.confirmations, top_k=2, journal_path=journal)
            logged = json.loads(journal.read_text(encoding="utf-8").strip())

        self.assertFalse(res["accepted"])
        self.assertEqual(res["decision"], "rejected")
        self.assertEqual(res["selected_model_version"], "act-1")
        self.assertEqual(logged["candidate_model_version"], "cand-bad")

    def test_unavailable_recall_keeps_active_with_reason(self):
        no_fraud_val, no_fraud_conf = build_confirmations_table(make_payments(frauds_per_day=0), delay_days=7)
        res_no_fraud = validate_candidate(_StubScorer(self.medium, "act-1"), _StubScorer(self.good, "cand-2"), no_fraud_val, self.decision, confirmations=no_fraud_conf, top_k=2, journal_path=None)
        res_pending = validate_candidate(_StubScorer(self.medium, "act-1"), _StubScorer(self.good, "cand-2"), self.validation, "2018-07-10T00:00:00Z", confirmations=self.confirmations, top_k=2, journal_path=None)
        res_empty = validate_candidate(_StubScorer({}, "act-1"), _StubScorer({}, "cand-2"), self.validation.iloc[0:0], self.decision, confirmations=self.confirmations, top_k=2, journal_path=None)

        for res, word in [(res_no_fraud, "Aucune fraude"), (res_pending, "Aucune journée"), (res_empty, "Aucun paiement")]:
            self.assertFalse(res["accepted"])
            self.assertEqual(res["decision"], "unavailable")
            self.assertEqual(res["selected_model_version"], "act-1")
            self.assertIsNone(res["candidate_recall_at_k"])
            self.assertIn(word, res["reason"])

    def test_anti_leakage_and_same_payments_with_daily_top_k(self):
        validation, confirmations = build_confirmations_table(make_payments(last_day="2018-07-10"), delay_days=7)
        scores_a = {r["TRANSACTION_ID"]: 0.95 if r["TX_AMOUNT"] >= 180.0 else 0.10 for _, r in validation.iterrows()}
        scores_b = {r["TRANSACTION_ID"]: 0.85 if r["TX_AMOUNT"] >= 180.0 else 0.20 for _, r in validation.iterrows()}
        active, candidate = _StubScorer(scores_a, "act-1"), _StubScorer(scores_b, "cand-2")

        future = validation.iloc[-1:].assign(TRANSACTION_ID=9999, TX_DATETIME=pd.Timestamp("2018-07-18T12:00:00Z"))
        corrupted = pd.concat([validation, future], ignore_index=True).assign(TX_FRAUD=0)
        pending_ids = set(validation.loc[validation["TX_DATETIME"].dt.strftime("%Y-%m-%d") == "2018-07-10", "TRANSACTION_ID"])
        tampered_conf = confirmations.copy()
        tampered_conf.loc[tampered_conf["TRANSACTION_ID"].isin(pending_ids), "TX_FRAUD"] = 1 - tampered_conf.loc[tampered_conf["TRANSACTION_ID"].isin(pending_ids), "TX_FRAUD"]

        # le 10 juillet finit a 13h, il reste donc en attente le 17 juillet a 10h
        res = validate_candidate(active, candidate, corrupted, "2018-07-17T10:00:00Z", confirmations=tampered_conf, top_k=2, journal_path=None)
        self.assertEqual(res["pending_days"], ["2018-07-10"])
        self.assertEqual(len(res["confirmed_days"]), 7)
        self.assertEqual(active.seen_ids, candidate.seen_ids)
        self.assertNotIn(9999, active.seen_ids)
        self.assertEqual(res["active_alerts"], 14)
        self.assertAlmostEqual(res["candidate_recall_at_k"], 1.0)

    def test_weekly_and_alert_strategies_and_cli_keep_baseline(self):
        raw = make_payments(first_day="2018-07-01", last_day="2018-07-17", per_day=20, frauds_per_day=4)
        features_table, confirmations = build_confirmations_table(raw, delay_days=7)
        split = retraining_split(features_table, confirmations, "2018-07-25T00:00:00Z", train_days=7)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            base_model = RandomForestClassifier(n_estimators=10, max_depth=3, random_state=0).fit(split.train[FEATURES], split.train["TX_FRAUD"])
            base_path = tmp / "baseline.joblib"
            joblib.dump({"model": base_model, "features": FEATURES}, base_path)
            sha_before = compute_file_sha256(base_path)

            params = dict(PARAMS, random_forest=dict(PARAMS["random_forest"], n_estimators=10))
            cand = train_candidate(split, params, FEATURES, "cand-shared", base_model_version=sha_before, candidates_dir=tmp / "cands", journal_path=tmp / "train.jsonl")

            weekly = validate_candidate(base_path, cand["model_path"], split.validation, split.info["decision_time"], top_k=5, strategy="weekly", candidate_id="cand-shared", journal_path=tmp / "w.jsonl")
            alert = validate_candidate(base_path, cand["model_path"], split.validation, split.info["decision_time"], top_k=5, strategy="alert", candidate_id="cand-shared", journal_path=tmp / "a.jsonl")
            self.assertEqual(weekly["decision"], alert["decision"])
            self.assertEqual(weekly["candidate_recall_at_k"], alert["candidate_recall_at_k"])
            self.assertEqual(compute_file_sha256(base_path), sha_before)

            scorer = FraudScorer(cand["model_path"])
            batch = _score_payments(split.validation, scorer)
            for idx, (_, row) in enumerate(split.validation.iterrows()):
                self.assertAlmostEqual(float(batch.iloc[idx]["score"]), scorer.score({k: row[k] for k in FEATURES})["score"], places=12)

            split_dir = save_split(split, tmp / "split")
            cli_journal = tmp / "cli.jsonl"
            with contextlib.redirect_stdout(io.StringIO()):
                code = main(["--active", str(base_path), "--candidate", str(cand["model_path"]), "--validation", str(split_dir / "validation.pkl"), "--decision", split.info["decision_time"], "--top-k", "5", "--strategy", "weekly", "--journal", str(cli_journal)])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(cli_journal.read_text(encoding="utf-8").strip())["decision"], weekly["decision"])

    def test_invalid_inputs_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            model_path = Path(tmpdir) / "m.joblib"
            model = RandomForestClassifier(n_estimators=5, random_state=0).fit(self.validation[FEATURES], [0, 1] * (len(self.validation) // 2))
            joblib.dump({"model": model, "features": FEATURES}, model_path)

            for bad_args in [
                (self.validation, "2018-07-17 00:00", self.confirmations, 2),
                (self.validation, self.decision, self.confirmations, 0),
                (self.validation, self.decision, self.confirmations, True),
                (pd.concat([self.validation, self.validation.iloc[:1]], ignore_index=True), self.decision, self.confirmations, 2),
                (self.validation, self.decision, None, 2),
            ]:
                with self.assertRaises(ValueError):
                    validate_candidate(model_path, model_path, bad_args[0], bad_args[1], confirmations=bad_args[2], top_k=bad_args[3], journal_path=None)

            with self.assertRaises(MissingFeaturesError):
                validate_candidate(model_path, model_path, self.validation.drop(columns=["TX_AMOUNT"]), self.decision, confirmations=self.confirmations, journal_path=None)

            nan_df, bool_df = self.validation.copy(), self.validation.copy()
            nan_df.loc[0, "TX_AMOUNT"] = np.nan
            bool_df["TX_AMOUNT"] = True
            for bad_df in (nan_df, bool_df):
                with self.assertRaises(InvalidFeatureValueError):
                    validate_candidate(model_path, model_path, bad_df, self.decision, confirmations=self.confirmations, journal_path=None)


if __name__ == "__main__":
    unittest.main()
