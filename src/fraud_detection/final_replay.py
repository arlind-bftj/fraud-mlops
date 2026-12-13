"""Lance les trois stratégies avec le protocole figé (#27) et un format de résultat commun."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

import pandas as pd
import yaml

from fraud_detection import alert_replay, retrain_trigger, retraining_data, weekly_replay
from fraud_detection.confirmed import confirmed_report_from_files
from fraud_detection.contracts import build_confirmations_table
from fraud_detection.prepare import DATA_REVISION, load_data
from fraud_detection.replay import generate_daily_alerts, record_day_scores, replay_day_features, replay_score_log_path
from fraud_detection.scoring import compute_file_sha256
from fraud_detection.validate_candidate import _score_payments
from fraud_detection.verify_replay import current_commit

PROTOCOL_PATH = Path("configs/final_replay.yaml")
STRATEGIES = ("fixed", "weekly", "alert")
MODES = ("verification", "comparison")
BUCKET = "mlops-baftiju-bucket"
GCS_PREFIX = "fraud-mlops/final-replay"
SUMMARY_NAME = "final_summary.json"


class ProtocolMismatchError(ValueError):
    pass


def load_protocol(path=PROTOCOL_PATH):
    path = Path(path)
    protocol = yaml.safe_load(path.read_text(encoding="utf-8"))
    protocol["_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    return protocol


def _day(value):
    return pd.Timestamp(value, tz="UTC")


def check_protocol(protocol, params, model_path=None):
    """Vérifie que params.yaml, le code et le modèle appliquent exactement le protocole figé."""
    periods, retraining, strategies = protocol["periods"], protocol["retraining"], protocol["strategies"]
    alert = strategies["alert"]
    replay = params["replay"]
    checks = {
        "params.label_delay_days": (params["label_delay_days"], protocol["label_delay_days"]),
        "params.top_k": (params["top_k"], protocol["alerts_per_day"]),
        "params.replay.data_start": (replay["data_start"], protocol["data"]["history_start"]),
        "params.replay.observation_end": (_day(replay["observation_end"]), _day(periods["last_labels_included"]) + pd.Timedelta(days=1)),
        "derniers labels de la période finale": (_day(periods["comparison"]["end_excluded"]) + pd.Timedelta(days=protocol["label_delay_days"] - 1), _day(periods["last_labels_included"])),
        "prepare.DATA_REVISION": (DATA_REVISION, protocol["data"]["revision"]),
        "retraining_data.TRAIN_DAYS": (retraining_data.TRAIN_DAYS, retraining["train_days"]),
        "retraining_data.VALIDATION_DAYS": (retraining_data.VALIDATION_DAYS, retraining["validation_days"]),
        "weekly_replay.DEFAULT_INTERVAL_DAYS": (weekly_replay.DEFAULT_INTERVAL_DAYS, strategies["weekly"]["interval_days"]),
        "retrain_trigger.DEFAULT_WINDOW_DAYS": (retrain_trigger.DEFAULT_WINDOW_DAYS, alert["window_days"]),
        "retrain_trigger.DEFAULT_DROP_THRESHOLD": (retrain_trigger.DEFAULT_DROP_THRESHOLD, alert["drop_threshold"]),
        "retrain_trigger.DEFAULT_COOLDOWN_DAYS": (retrain_trigger.DEFAULT_COOLDOWN_DAYS, alert["cooldown_days"]),
    }
    for mode in MODES:
        checks[f"params.replay.modes.{mode}.start"] = (replay["modes"][mode]["start"], periods[mode]["start"])
        checks[f"params.replay.modes.{mode}.end"] = (replay["modes"][mode]["end"], periods[mode]["end_excluded"])
    if model_path is not None:
        checks["empreinte du modèle de départ"] = (compute_file_sha256(model_path), protocol["initial_model"]["sha256"])
    differences = [f"{name} : {found} au lieu de {expected}" for name, (found, expected) in checks.items() if found != expected]
    if differences:
        raise ProtocolMismatchError("Le protocole figé n'est pas respecté :\n- " + "\n- ".join(differences))
    return True


def run_fixed_replay(params, run_id, start, end, top_k, output_dir, model_path, raw):
    start_ts, end_ts = _day(start), _day(end)
    as_of = end_ts + pd.Timedelta(days=params["label_delay_days"])
    payments, confirmations = build_confirmations_table(raw, delay_days=params["label_delay_days"])
    scorer = weekly_replay._load_cpu_scorer(model_path)

    log_path = replay_score_log_path(output_dir, run_id, "fixed")
    run_dir = log_path.parent
    run_dir.mkdir(parents=True, exist_ok=True)
    daily_models = []
    for day in pd.date_range(start_ts, end_ts, inclusive="left"):
        day_scores = _score_payments(replay_day_features(payments, confirmations, day, params), scorer)
        log_path = record_day_scores(day_scores, strategy="fixed", run_id=run_id, output_dir=output_dir)
        daily_models.append({"day": day.strftime("%Y-%m-%d"), "transactions": len(day_scores), "model_version": scorer.model_version})
        print(f"{day:%Y-%m-%d} : {len(day_scores)} paiements notés", flush=True)

    alerts_path = run_dir / "alerts.csv"
    generate_daily_alerts(log_path, top_k=top_k, alerts_output_path=alerts_path)
    summary, daily = confirmed_report_from_files(log_path, confirmations, as_of, alerts_path=alerts_path, top_k=top_k)
    daily_path = run_dir / "daily.csv"
    daily.assign(day=daily["day"].dt.strftime("%Y-%m-%d"), model_version=scorer.model_version).to_csv(daily_path, index=False)
    decisions_path = run_dir / "decisions.jsonl"
    decisions_path.write_text("", encoding="utf-8")
    report = {
        "run_id": str(run_id), "strategy": "fixed", "commit": current_commit(), "initial_model_path": str(model_path),
        "initial_model_version": scorer.model_version, "final_model_version": scorer.model_version,
        "period_start": start_ts.strftime("%Y-%m-%d"), "period_end_excluded": end_ts.strftime("%Y-%m-%d"), "labels_until": as_of.isoformat(),
        "top_k": top_k, "retraining_counts": {"trained": 0, "accepted": 0, "rejected": 0}, "total_fit_seconds": 0.0,
        "daily_models": daily_models, "decisions": [], "summary": summary, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    report_path = run_dir / "report.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report, [log_path, alerts_path, daily_path, decisions_path, report_path]


def common_summary(report, protocol, mode):
    """Même format pour les trois stratégies, quel que soit le rapport détaillé."""
    counts, summary = report["retraining_counts"], report["summary"]
    return {
        "protocol_version": protocol["protocol_version"],
        "protocol_sha256": protocol["_sha256"],
        "mode": mode,
        "strategy": report["strategy"],
        "run_id": report["run_id"],
        "commit": report["commit"],
        "period_start": report["period_start"],
        "period_end_excluded": report["period_end_excluded"],
        "labels_until": report["labels_until"],
        "initial_model_version": report["initial_model_version"],
        "final_model_version": report["final_model_version"],
        "model_versions_used": len({row["model_version"] for row in report["daily_models"]}),
        "confirmed_days": len(summary["confirmed_days"]),
        "pending_days": len(summary["pending_days"]),
        **{key: summary[key] for key in ["transactions", "frauds", "alerts", "detected_frauds", "recall_at_k", "precision_at_k", "average_precision"]},
        "candidates_trained": counts.get("trained", 0),
        "candidates_accepted": counts.get("accepted", 0),
        "candidates_rejected": counts.get("rejected", 0),
        "total_fit_seconds": report["total_fit_seconds"],
    }


def run_strategy(protocol, params, strategy, mode, run_id, output_dir="results/final-replay", model_path=None, raw=None):
    if strategy not in STRATEGIES:
        raise ValueError(f"Stratégie inconnue : {strategy}")
    if mode not in MODES:
        raise ValueError(f"Mode inconnu : {mode}")
    model_path = Path(model_path or protocol["initial_model"]["path"])
    period = protocol["periods"][mode]
    start, end = period["start"], period["end_excluded"]
    top_k = protocol["alerts_per_day"]
    retraining = protocol["retraining"]
    if raw is None:
        raw, _ = load_data({"data_start": protocol["data"]["history_start"], "test_end": end})

    if strategy == "fixed":
        report, files = run_fixed_replay(params, run_id, start, end, top_k, output_dir, model_path, raw)
    elif strategy == "weekly":
        report, files = weekly_replay.run_weekly_replay(
            params, run_id, start=start, end=end, strategy="weekly", interval_days=protocol["strategies"]["weekly"]["interval_days"],
            train_days=retraining["train_days"], validation_days=retraining["validation_days"], top_k=top_k, output_dir=output_dir, model_path=model_path, raw=raw,
        )
    else:
        alert = protocol["strategies"]["alert"]
        report, files = alert_replay.run_alert_replay(
            params, run_id, start=start, end=end, strategy="alert", reference_recall=alert["reference_recall"], window_days=alert["window_days"],
            drop_threshold=alert["drop_threshold"], cooldown_days=alert["cooldown_days"], train_days=retraining["train_days"],
            validation_days=retraining["validation_days"], top_k=top_k, output_dir=output_dir, model_path=model_path, raw=raw,
        )

    summary = common_summary(report, protocol, mode)
    summary_path = Path(files[-1]).parent / SUMMARY_NAME
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return summary, [*files, summary_path]


def compare_summaries(summaries, protocol):
    by_strategy = {summary["strategy"]: summary for summary in summaries}
    if set(by_strategy) != set(STRATEGIES):
        raise ValueError("Il faut un résumé pour chacune des trois stratégies")
    if len({summary["protocol_sha256"] for summary in summaries}) != 1 or len({summary["mode"] for summary in summaries}) != 1:
        raise ValueError("Les trois résumés doivent venir du même protocole et de la même période")
    weekly, alert = by_strategy["weekly"], by_strategy["alert"]
    criterion = protocol["success_criterion"]
    recall_ratio = alert["recall_at_k"] / weekly["recall_at_k"] if weekly["recall_at_k"] else None
    trained_ratio = alert["candidates_trained"] / weekly["candidates_trained"] if weekly["candidates_trained"] else None
    return {
        "strategies": [by_strategy[name] for name in STRATEGIES],
        "alert_recall_vs_weekly": recall_ratio,
        "alert_trained_vs_weekly": trained_ratio,
        "objective_met": recall_ratio is not None and trained_ratio is not None
        and recall_ratio >= criterion["min_recall_ratio_vs_weekly"] and trained_ratio <= criterion["max_trained_ratio_vs_weekly"],
    }


def comparison_markdown(comparison):
    lines = [
        "| Stratégie | Paiements | Fraudes | Alertes | Fraudes détectées | Recall@100 | Precision@100 | AP | Candidats entraînés | Acceptés | Versions utilisées |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in comparison["strategies"]:
        lines.append(
            f"| {row['strategy']} | {row['transactions']} | {row['frauds']} | {row['alerts']} | {row['detected_frauds']} | "
            f"{row['recall_at_k']:.4f} | {row['precision_at_k']:.4f} | {row['average_precision']:.4f} | "
            f"{row['candidates_trained']} | {row['candidates_accepted']} | {row['model_versions_used']} |"
        )
    recall_ratio, trained_ratio = comparison["alert_recall_vs_weekly"], comparison["alert_trained_vs_weekly"]
    lines.append("")
    lines.append(f"Rappel alerte / hebdomadaire : {'non calculable' if recall_ratio is None else f'{recall_ratio:.3f}'}")
    lines.append(f"Candidats alerte / hebdomadaire : {'non calculable' if trained_ratio is None else f'{trained_ratio:.3f}'}")
    lines.append(f"Objectif SMART 3 atteint : {'oui' if comparison['objective_met'] else 'non'}")
    return "\n".join(lines)


def upload_run(files, mode, run_id, strategy):
    from google.cloud import storage

    bucket = storage.Client().bucket(BUCKET)
    prefix = f"{GCS_PREFIX}/{mode}/{run_id}/{strategy}"
    run_dir = Path(files[-1]).parent
    for path in sorted(p for p in run_dir.rglob("*") if p.is_file()):
        # if_generation_match=0 empêche d'écraser un résultat déjà archivé
        bucket.blob(f"{prefix}/{path.relative_to(run_dir).as_posix()}").upload_from_filename(str(path), if_generation_match=0)
    return f"gs://{BUCKET}/{prefix}/"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strategy", choices=STRATEGIES)
    parser.add_argument("--mode", choices=MODES, default="verification")
    parser.add_argument("--confirm-final-period", action="store_true", help="obligatoire pour ouvrir la période finale (#28)")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--output-dir", default="results/final-replay")
    parser.add_argument("--protocol", default=str(PROTOCOL_PATH))
    parser.add_argument("--upload", action="store_true", help="archiver les résultats dans GCS")
    parser.add_argument("--compare", default=None, help="dossier contenant les final_summary.json des trois stratégies")
    args = parser.parse_args(argv)

    protocol = load_protocol(args.protocol)
    if args.compare:
        summaries = [json.loads(path.read_text(encoding="utf-8")) for path in sorted(Path(args.compare).rglob(SUMMARY_NAME))]
        print(comparison_markdown(compare_summaries(summaries, protocol)))
        return 0
    if args.strategy is None:
        parser.error("--strategy est obligatoire sans --compare")
    if args.mode == "comparison" and not args.confirm_final_period:
        parser.error("La période finale ne s'ouvre qu'avec --confirm-final-period, une seule fois, dans #28")

    params = yaml.safe_load(Path("params.yaml").read_text(encoding="utf-8"))
    check_protocol(protocol, params, model_path=protocol["initial_model"]["path"])
    run_id = args.run_id or f"final-{args.mode}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{current_commit()[:7]}"
    summary, files = run_strategy(protocol, params, args.strategy, args.mode, run_id, output_dir=args.output_dir)

    print(f"Protocole : version {summary['protocol_version']}, empreinte {summary['protocol_sha256'][:12]}")
    print(f"Commit : {summary['commit']}")
    print(f"Stratégie : {summary['strategy']} | période : {summary['period_start']} au {summary['period_end_excluded']} (exclu)")
    print(f"Paiements : {summary['transactions']} | alertes : {summary['alerts']} | fraudes détectées : {summary['detected_frauds']} sur {summary['frauds']}")
    print(f"Recall@100 : {summary['recall_at_k']} | Precision@100 : {summary['precision_at_k']} | AP : {summary['average_precision']}")
    print(f"Candidats entraînés : {summary['candidates_trained']} | acceptés : {summary['candidates_accepted']} | refusés : {summary['candidates_rejected']}")
    print(f"Résumé : {files[-1]}")
    if args.upload:
        print(f"Archivé dans : {upload_run(files, args.mode, run_id, args.strategy)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
