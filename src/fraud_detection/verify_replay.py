"""Rejoue la période du séminaire avec la forêt fixe et vérifie qu'on retrouve la baseline."""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import yaml

from fraud_detection.confirmed import confirmed_report_from_files
from fraud_detection.contracts import build_confirmations_table
from fraud_detection.prepare import load_data
from fraud_detection.replay import generate_daily_alerts, replay_score_log_path, run_replay_day
from fraud_detection.scoring import DEFAULT_MODEL_PATH, FraudScorer

BUCKET = "mlops-baftiju-bucket"
GCS_PREFIX = "fraud-mlops/replay"
COUNT_KEYS = ["transactions", "frauds", "alerts", "detected_frauds"]
RATE_KEYS = ["recall_at_k", "precision_at_k", "average_precision"]


def current_commit():
    if os.environ.get("GITHUB_SHA"):
        return os.environ["GITHUB_SHA"]
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def verification_window(params):
    window = params["replay"]["modes"]["verification"]
    start = pd.Timestamp(window["start"], tz="UTC")
    end = pd.Timestamp(window["end"], tz="UTC")
    # Le dernier paiement du dernier jour est confirmé au plus tard 7 jours après la fin de la période
    as_of = end + pd.Timedelta(days=params["label_delay_days"])
    return start, end, as_of


def compare_with_baseline(summary, expected):
    checks = {}
    for key in COUNT_KEYS:
        checks[key] = {"replay": summary[key], "seminar": expected[key], "ok": summary[key] == expected[key]}
    for key in RATE_KEYS:
        ok = summary[key] is not None and abs(summary[key] - expected[key]) <= 1e-9
        checks[key] = {"replay": summary[key], "seminar": expected[key], "ok": ok}
    return checks


def upload_to_gcs(files, run_id):
    from google.cloud import storage

    bucket = storage.Client().bucket(BUCKET)
    prefix = f"{GCS_PREFIX}/{run_id}"
    for path in files:
        # if_generation_match=0 empêche d'écraser un rejeu déjà archivé
        bucket.blob(f"{prefix}/{Path(path).name}").upload_from_filename(str(path), if_generation_match=0)
    return f"gs://{BUCKET}/{prefix}/"


def run_verification(params, run_id, output_dir="results/replay", model_path=DEFAULT_MODEL_PATH, metrics_path="results/baseline/metrics.json", raw=None):
    start, end, as_of = verification_window(params)
    if raw is None:
        raw, _ = load_data({"data_start": params["replay"]["data_start"], "test_end": end.strftime("%Y-%m-%d")})
    payments, confirmations = build_confirmations_table(raw, delay_days=params["label_delay_days"])

    scorer = FraudScorer(model_path)
    # La même forêt sert pendant toute la période ; un seul cœur suffit pour noter un paiement à la fois
    if hasattr(scorer.model, "n_jobs"):
        scorer.model.n_jobs = 1

    for day in pd.date_range(start, end, inclusive="left"):
        result = run_replay_day(payments, confirmations, day, params, strategy="fixed", run_id=run_id, output_dir=output_dir, scorer=scorer)
        print(f"{day:%Y-%m-%d} : {len(result['scores'])} paiements notés", flush=True)

    log_path = replay_score_log_path(output_dir, run_id, "fixed")
    run_dir = log_path.parent
    alerts_path = run_dir / "alerts.csv"
    generate_daily_alerts(log_path, top_k=params["top_k"], alerts_output_path=alerts_path)
    summary, daily = confirmed_report_from_files(log_path, confirmations, as_of, alerts_path=alerts_path, top_k=params["top_k"])

    metrics = json.loads(Path(metrics_path).read_text())
    expected = metrics["test"][metrics["selected_model"]]
    checks = compare_with_baseline(summary, expected)
    report = {
        "run_id": run_id,
        "strategy": "fixed",
        "commit": current_commit(),
        "model_path": str(model_path),
        "model_version": scorer.model_version,
        "period_start": start.strftime("%Y-%m-%d"),
        "period_end_excluded": end.strftime("%Y-%m-%d"),
        "labels_until": as_of.isoformat(),
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "summary": summary,
        "checks": checks,
        "matches_seminar": all(check["ok"] for check in checks.values()),
    }
    daily_path = run_dir / "daily.csv"
    daily.assign(day=daily["day"].dt.strftime("%Y-%m-%d")).to_csv(daily_path, index=False)
    report_path = run_dir / "report.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    return report, [log_path, alerts_path, daily_path, report_path]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--upload", action="store_true", help="archiver le journal et le bilan dans GCS")
    args = parser.parse_args(argv)

    params = yaml.safe_load(Path("params.yaml").read_text())
    run_id = args.run_id or f"verification-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{current_commit()[:7]}"
    report, files = run_verification(params, run_id)

    for key, check in report["checks"].items():
        status = "OK" if check["ok"] else "DIFFÉRENT"
        print(f"{key:<18} rejeu {check['replay']}  séminaire {check['seminar']}  {status}")
    print(f"Identifiant du rejeu : {run_id}")
    print(f"Version du modèle : {report['model_version']}")
    print(f"Bilan local : {files[-1]}")
    if args.upload:
        print(f"Archivé dans : {upload_to_gcs(files, run_id)}")
    if not report["matches_seminar"]:
        print("Le rejeu ne reproduit pas la baseline du séminaire", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
