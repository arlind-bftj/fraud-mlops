"""Rejoue une periode avec reentrainement declenche par alerte."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

import pandas as pd
import yaml

from fraud_detection.confirmed import confirmed_report, confirmed_report_from_files
from fraud_detection.contracts import build_confirmations_table
from fraud_detection.prepare import get_replay_period, load_data
from fraud_detection.replay import generate_daily_alerts, record_day_scores, replay_day_features, replay_score_log_path
from fraud_detection.retrain_trigger import DEFAULT_COOLDOWN_DAYS, DEFAULT_DROP_THRESHOLD, DEFAULT_VALIDATION_PATH, DEFAULT_WINDOW_DAYS, compute_reference_recall, evaluate_retrain_trigger
from fraud_detection.retraining_data import TRAIN_DAYS, VALIDATION_DAYS, stack_feature_tables
from fraud_detection.scoring import DEFAULT_MODEL_PATH
from fraud_detection.validate_candidate import _score_payments
from fraud_detection.verify_replay import current_commit
from fraud_detection.weekly_replay import _load_cpu_scorer, _utc_timestamp, attempt_retraining, prepare_history_features

DEFAULT_STRATEGY = "alert"
TRIGGER_FIELDS = ("should_retrain", "reason", "reference_recall", "recall_7d", "recall_drop", "drop_threshold", "window_start", "window_end", "window_frauds", "window_detected_frauds", "confirmed_days_available", "confirmed_days_since_retrain", "last_retrain_date", "last_retrain_id")
CANDIDATE_FIELDS = ("candidate_id", "candidate_model_path", "candidate_model_version", "train_start", "train_end", "validation_start", "validation_end", "train_payments", "train_frauds", "validation_payments", "validation_frauds", "fit_seconds", "active_recall_at_k", "candidate_recall_at_k")


def _build_decision_record(run_id, strategy, decision_time, trigger, active_version_before, active_version_after, retrain_record=None):
    decision_ts = _utc_timestamp(decision_time)
    accepted = False if retrain_record is None else bool(retrain_record["accepted"])

    record = {"run_id": str(run_id), "strategy": str(strategy), "decision_date": decision_ts.strftime("%Y-%m-%d"), "decision_time": decision_ts.isoformat()}
    record.update({k: trigger[k] for k in TRIGGER_FIELDS})
    record["trained"] = False if retrain_record is None else bool(retrain_record["trained"])
    record.update({k: None if retrain_record is None else retrain_record[k] for k in CANDIDATE_FIELDS})
    record.update({
        "active_model_version_before": active_version_before,
        "active_model_version_after": active_version_after,
        "accepted": accepted,
        "decision": "not_triggered" if retrain_record is None else retrain_record["decision"],
        "replacement": "replaced" if accepted else "kept",
        "retraining_reason": None if retrain_record is None else retrain_record["reason"],
    })
    return record


def run_alert_replay(params, run_id, start=None, end=None, mode="verification", strategy=DEFAULT_STRATEGY, reference_recall=None, validation_path=DEFAULT_VALIDATION_PATH, window_days=DEFAULT_WINDOW_DAYS, drop_threshold=DEFAULT_DROP_THRESHOLD, cooldown_days=DEFAULT_COOLDOWN_DAYS, train_days=TRAIN_DAYS, validation_days=VALIDATION_DAYS, top_k=None, output_dir="results/replay", model_path=DEFAULT_MODEL_PATH, raw=None):
    if start is None or end is None:
        period = get_replay_period(params, mode=mode)
        start = period["start"] if start is None else start
        end = period["end"] if end is None else end

    start_ts, end_ts = _utc_timestamp(start), _utc_timestamp(end)
    if start_ts >= end_ts:
        raise ValueError("La fin du rejeu doit suivre le début")

    eval_top_k = params["top_k"] if top_k is None else top_k
    as_of = end_ts + pd.Timedelta(days=params["label_delay_days"])

    if raw is None:
        raw, _ = load_data({"data_start": params["replay"]["data_start"], "test_end": end_ts.strftime("%Y-%m-%d")})
    payments, confirmations = build_confirmations_table(raw, delay_days=params["label_delay_days"])

    active_scorer = _load_cpu_scorer(model_path)
    initial_version = active_scorer.model_version

    if reference_recall is None:
        reference_recall = compute_reference_recall(model=active_scorer, validation_path=validation_path, top_k=eval_top_k)["reference_recall"]
    if reference_recall is None:
        raise ValueError("Impossible de calculer le rappel de référence sur la validation")

    log_path = replay_score_log_path(output_dir, run_id, strategy)
    run_dir = log_path.parent
    run_dir.mkdir(parents=True, exist_ok=True)
    candidates_dir = run_dir / "candidates"

    pre_replay = prepare_history_features(payments, confirmations, start_ts, params)
    feature_tables = [pre_replay] if not pre_replay.empty else []
    score_tables, decisions, daily_models = [], [], []
    last_retrain_date, last_retrain_id = None, None

    for day in pd.date_range(start_ts, end_ts, inclusive="left"):
        if score_tables:
            _, confirmed_daily = confirmed_report(pd.concat(score_tables, ignore_index=True), confirmations, as_of=day, top_k=eval_top_k)
        else:
            confirmed_daily = pd.DataFrame(columns=["day", "frauds", "detected_frauds"])

        trigger = evaluate_retrain_trigger(reference_recall, confirmed_daily, last_retrain_date=last_retrain_date, last_retrain_id=last_retrain_id, window_days=window_days, drop_threshold=drop_threshold, cooldown_days=cooldown_days)
        version_before, retrain_record = active_scorer.model_version, None

        if trigger["should_retrain"]:
            candidate_id = f"{strategy}-{day:%Y%m%d}"
            history = stack_feature_tables(*feature_tables) if feature_tables else pd.DataFrame(columns=["TRANSACTION_ID", "TX_DATETIME"])
            active_scorer, retrain_record = attempt_retraining(active_scorer, history, confirmations, day, params, strategy, run_id, candidate_id, candidates_dir, train_days=train_days, validation_days=validation_days, top_k=eval_top_k, base_model_version=initial_version)
            if retrain_record["trained"]:
                # le cooldown repart apres toute tentative entrainee meme si le candidat est refuse
                last_retrain_date, last_retrain_id = day, candidate_id

        decision_record = _build_decision_record(run_id, strategy, day, trigger, version_before, active_scorer.model_version, retrain_record=retrain_record)
        decisions.append(decision_record)

        day_features = replay_day_features(payments, confirmations, day, params)
        day_scores = _score_payments(day_features, active_scorer)
        log_path = record_day_scores(day_scores, strategy=strategy, run_id=run_id, output_dir=output_dir)
        if not day_features.empty:
            feature_tables.append(day_features)
        if not day_scores.empty:
            score_tables.append(day_scores)

        daily_models.append({"day": day.strftime("%Y-%m-%d"), "transactions": len(day_scores), "model_version": active_scorer.model_version, "should_retrain": trigger["should_retrain"], "trigger_reason": trigger["reason"], "decision": decision_record["decision"], "replacement": decision_record["replacement"]})

    alerts_path = run_dir / "alerts.csv"
    generate_daily_alerts(log_path, top_k=eval_top_k, alerts_output_path=alerts_path)
    summary, daily = confirmed_report_from_files(log_path, confirmations, as_of, alerts_path=alerts_path, top_k=eval_top_k)

    decisions_path = run_dir / "decisions.jsonl"
    decisions_path.write_text("".join(json.dumps(d, ensure_ascii=False) + "\n" for d in decisions), encoding="utf-8")

    day_to_version = {row["day"]: row["model_version"] for row in daily_models}
    daily_path = run_dir / "daily.csv"
    daily["day"] = pd.Series(dtype="object") if daily.empty else daily["day"].dt.strftime("%Y-%m-%d")
    daily["model_version"] = pd.Series(dtype="object") if daily.empty else daily["day"].map(day_to_version)
    daily.to_csv(daily_path, index=False)

    retraining_counts = {"decisions": len(decisions), "triggered": sum(1 for d in decisions if d["should_retrain"]), "trained": sum(1 for d in decisions if d["trained"]), **{k: sum(1 for d in decisions if d["decision"] == k) for k in ("accepted", "rejected", "unavailable", "skipped", "not_triggered")}}
    report = {
        "run_id": str(run_id), "strategy": str(strategy), "commit": current_commit(), "initial_model_path": str(model_path),
        "initial_model_version": initial_version, "final_model_version": active_scorer.model_version,
        "period_start": start_ts.strftime("%Y-%m-%d"), "period_end_excluded": end_ts.strftime("%Y-%m-%d"), "labels_until": as_of.isoformat(),
        "reference_recall": reference_recall, "window_days": window_days, "drop_threshold": drop_threshold, "cooldown_days": cooldown_days,
        "train_days": train_days, "validation_days": validation_days, "top_k": eval_top_k,
        "triggered_dates": [d["decision_date"] for d in decisions if d["should_retrain"]], "retraining_counts": retraining_counts,
        "total_fit_seconds": round(sum(d["fit_seconds"] or 0.0 for d in decisions), 3),
        "daily_models": daily_models, "decisions": decisions, "summary": summary, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    report_path = run_dir / "report.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report, [log_path, alerts_path, daily_path, decisions_path, report_path]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for flag, default in [("--mode", "verification"), ("--start", None), ("--end", None), ("--strategy", DEFAULT_STRATEGY), ("--run-id", None), ("--output-dir", "results/replay"), ("--model-path", str(DEFAULT_MODEL_PATH)), ("--validation-path", str(DEFAULT_VALIDATION_PATH)), ("--params-path", "params.yaml")]:
        parser.add_argument(flag, default=default)
    for flag, default in [("--reference-recall", None), ("--drop-threshold", DEFAULT_DROP_THRESHOLD)]:
        parser.add_argument(flag, type=float, default=default)
    for flag, default in [("--window-days", DEFAULT_WINDOW_DAYS), ("--cooldown-days", DEFAULT_COOLDOWN_DAYS), ("--train-days", TRAIN_DAYS), ("--validation-days", VALIDATION_DAYS), ("--top-k", None)]:
        parser.add_argument(flag, type=int, default=default)
    args = parser.parse_args(argv)

    params = yaml.safe_load(Path(args.params_path).read_text(encoding="utf-8"))
    run_id = args.run_id or f"alert-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{current_commit()[:7]}"
    report, files = run_alert_replay(params, run_id, start=args.start, end=args.end, mode=args.mode, strategy=args.strategy, reference_recall=args.reference_recall, validation_path=args.validation_path, window_days=args.window_days, drop_threshold=args.drop_threshold, cooldown_days=args.cooldown_days, train_days=args.train_days, validation_days=args.validation_days, top_k=args.top_k, output_dir=args.output_dir, model_path=args.model_path)

    counts = report["retraining_counts"]
    print(f"Identifiant du rejeu : {run_id}")
    print(f"Décisions : {counts['decisions']} | alertes : {counts['triggered']} | entraînées : {counts['trained']} | acceptées : {counts['accepted']} | refusées : {counts['rejected']}")
    print(f"Modèle initial : {report['initial_model_version'][:12]} -> final : {report['final_model_version'][:12]}")
    print(f"Bilan local : {files[-1]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
