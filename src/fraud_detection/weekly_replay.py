"""Rejoue une periode avec tentative de reentrainement hebdomadaire."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

import pandas as pd
import yaml

from fraud_detection.confirmed import confirmed_report_from_files
from fraud_detection.contracts import available_confirmations, build_confirmations_table
from fraud_detection.prepare import get_replay_period, load_data, make_features
from fraud_detection.replay import generate_daily_alerts, record_day_scores, replay_day_features, replay_score_log_path
from fraud_detection.retraining_data import InsufficientHistoryError, TRAIN_DAYS, VALIDATION_DAYS, retraining_split, stack_feature_tables
from fraud_detection.scoring import DEFAULT_MODEL_PATH, FraudScorer
from fraud_detection.train import build_feature_sets
from fraud_detection.train_candidate import train_candidate
from fraud_detection.validate_candidate import _score_payments, validate_candidate
from fraud_detection.verify_replay import current_commit

DEFAULT_STRATEGY = "weekly"
DEFAULT_INTERVAL_DAYS = 7


def _utc_timestamp(value):
    moment = pd.Timestamp(value)
    return moment.tz_localize("UTC") if moment.tzinfo is None or moment.utcoffset() is None else moment.tz_convert("UTC")


def _load_cpu_scorer(model_path):
    scorer = FraudScorer(model_path)
    # on garde un coeur par appel pour eviter de saturer le cpu dans la boucle
    if hasattr(scorer.model, "n_jobs"):
        scorer.model.n_jobs = 1
    return scorer


def weekly_schedule(start, end, interval_days=DEFAULT_INTERVAL_DAYS):
    if type(interval_days) is not int or interval_days <= 0:
        raise ValueError("L'intervalle doit être un entier positif")
    start_ts, end_ts = _utc_timestamp(start), _utc_timestamp(end)
    if start_ts >= end_ts:
        raise ValueError("La fin du rejeu doit suivre le début")
    days = pd.date_range(start_ts, end_ts, inclusive="left")
    return [day for idx, day in enumerate(days) if idx % interval_days == 0]


def prepare_history_features(history_payments, confirmations, before_time, params):
    cutoff = _utc_timestamp(before_time)
    payments = history_payments.copy()
    payments["TX_DATETIME"] = pd.to_datetime(payments["TX_DATETIME"], utc=True)

    # on exclut tout paiement posterieur au debut du rejeu
    visible = payments.loc[payments["TX_DATETIME"] < cutoff].sort_values(["TX_DATETIME", "TRANSACTION_ID"]).reset_index(drop=True)
    if visible.empty:
        return pd.DataFrame(columns=["TRANSACTION_ID", "TX_DATETIME"])

    confirmed = available_confirmations(confirmations, cutoff)[["TRANSACTION_ID", "TX_FRAUD"]]
    merged = visible.drop(columns=["TX_FRAUD"], errors="ignore").merge(confirmed, on="TRANSACTION_ID", how="left")
    merged["TX_FRAUD"] = merged["TX_FRAUD"].fillna(0).astype(int)

    raw_features = make_features(merged, params["history_windows_days"], params.get("terminal_windows_days"), params["label_delay_days"], params.get("amount_ratios", False))
    feature_columns = build_feature_sets(list(raw_features.columns))["terminal_ratios"]
    return pd.concat([merged[["TRANSACTION_ID", "TX_DATETIME"]], raw_features[feature_columns]], axis=1).reset_index(drop=True)


def attempt_retraining(active_scorer, feature_history, confirmations, decision_time, params, strategy, run_id, candidate_id, candidates_dir, train_days=TRAIN_DAYS, validation_days=VALIDATION_DAYS, top_k=None, base_model_version=None):
    decision = _utc_timestamp(decision_time)
    eval_top_k = params["top_k"] if top_k is None else top_k
    candidates_dir = Path(candidates_dir)
    record = {
        "run_id": str(run_id), "strategy": str(strategy), "scheduled_date": decision.strftime("%Y-%m-%d"), "decision_time": decision.isoformat(),
        "trained": False, "candidate_id": None, "candidate_model_path": None, "candidate_model_version": None,
        "active_model_version_before": active_scorer.model_version, "active_model_version_after": active_scorer.model_version,
        "accepted": False, "decision": "skipped", "reason": "",
        **{k: None for k in ("train_start", "train_end", "validation_start", "validation_end", "train_payments", "train_frauds", "validation_payments", "validation_frauds", "fit_seconds", "active_recall_at_k", "candidate_recall_at_k")},
    }

    try:
        split = retraining_split(feature_history, confirmations, decision, train_days=train_days, validation_days=validation_days)
    except InsufficientHistoryError as exc:
        record["reason"] = str(exc)
        return active_scorer, record

    candidate_entry = train_candidate(split, params, list(active_scorer.features), candidate_id, base_model_version=base_model_version or active_scorer.model_version, candidates_dir=candidates_dir, journal_path=candidates_dir / "train_journal.jsonl")
    validation_entry = validate_candidate(active_scorer, candidate_entry["model_path"], split.validation, decision, confirmations=confirmations, top_k=eval_top_k, strategy=strategy, candidate_id=candidate_id, journal_path=candidates_dir / "validation_journal.jsonl")
    next_scorer = _load_cpu_scorer(candidate_entry["model_path"]) if validation_entry["accepted"] else active_scorer

    record.update({
        "trained": True, "candidate_id": candidate_id, "candidate_model_path": candidate_entry["model_path"], "candidate_model_version": candidate_entry["model_version"],
        "active_model_version_after": next_scorer.model_version, "accepted": validation_entry["accepted"], "decision": validation_entry["decision"], "reason": validation_entry["reason"],
        "train_start": candidate_entry["train_start"], "train_end": candidate_entry["train_end"], "validation_start": candidate_entry["validation_start"], "validation_end": candidate_entry["validation_end"],
        "train_payments": candidate_entry["train_payments"], "train_frauds": candidate_entry["train_frauds"], "validation_payments": split.info["validation_payments"], "validation_frauds": split.info["validation_frauds"],
        "fit_seconds": candidate_entry["fit_seconds"], "active_recall_at_k": validation_entry["active_recall_at_k"], "candidate_recall_at_k": validation_entry["candidate_recall_at_k"],
    })
    return next_scorer, record


def run_weekly_replay(params, run_id, start=None, end=None, mode="verification", strategy=DEFAULT_STRATEGY, interval_days=DEFAULT_INTERVAL_DAYS, train_days=TRAIN_DAYS, validation_days=VALIDATION_DAYS, top_k=None, output_dir="results/replay", model_path=DEFAULT_MODEL_PATH, raw=None):
    if start is None or end is None:
        period = get_replay_period(params, mode=mode)
        start = period["start"] if start is None else start
        end = period["end"] if end is None else end

    start_ts, end_ts = _utc_timestamp(start), _utc_timestamp(end)
    schedule = weekly_schedule(start_ts, end_ts, interval_days=interval_days)
    schedule_set = set(schedule)
    eval_top_k = params["top_k"] if top_k is None else top_k
    as_of = end_ts + pd.Timedelta(days=params["label_delay_days"])

    if raw is None:
        raw, _ = load_data({"data_start": params["replay"]["data_start"], "test_end": end_ts.strftime("%Y-%m-%d")})
    payments, confirmations = build_confirmations_table(raw, delay_days=params["label_delay_days"])

    active_scorer = _load_cpu_scorer(model_path)
    initial_version = active_scorer.model_version

    log_path = replay_score_log_path(output_dir, run_id, strategy)
    run_dir = log_path.parent
    run_dir.mkdir(parents=True, exist_ok=True)
    candidates_dir = run_dir / "candidates"
    pre_replay = prepare_history_features(payments, confirmations, start_ts, params)
    feature_tables = [pre_replay] if not pre_replay.empty else []
    decisions, daily_models = [], []

    for day in pd.date_range(start_ts, end_ts, inclusive="left"):
        decision_record = None
        if day in schedule_set:
            history = stack_feature_tables(*feature_tables) if feature_tables else pd.DataFrame(columns=["TRANSACTION_ID", "TX_DATETIME"])
            active_scorer, decision_record = attempt_retraining(active_scorer, history, confirmations, day, params, strategy, run_id, f"{strategy}-{day:%Y%m%d}", candidates_dir, train_days=train_days, validation_days=validation_days, top_k=eval_top_k, base_model_version=initial_version)
            decisions.append(decision_record)

        day_features = replay_day_features(payments, confirmations, day, params)
        day_scores = _score_payments(day_features, active_scorer)
        log_path = record_day_scores(day_scores, strategy=strategy, run_id=run_id, output_dir=output_dir)
        if not day_features.empty:
            feature_tables.append(day_features)

        daily_models.append({"day": day.strftime("%Y-%m-%d"), "transactions": len(day_scores), "model_version": active_scorer.model_version, "scheduled_decision": day in schedule_set, "decision": decision_record["decision"] if decision_record else None})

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

    retraining_counts = {"scheduled": len(decisions), "trained": sum(1 for d in decisions if d["trained"]), **{k: sum(1 for d in decisions if d["decision"] == k) for k in ("accepted", "rejected", "unavailable", "skipped")}}
    report = {
        "run_id": str(run_id), "strategy": str(strategy), "commit": current_commit(), "initial_model_path": str(model_path),
        "initial_model_version": initial_version, "final_model_version": active_scorer.model_version,
        "period_start": start_ts.strftime("%Y-%m-%d"), "period_end_excluded": end_ts.strftime("%Y-%m-%d"), "labels_until": as_of.isoformat(),
        "interval_days": interval_days, "train_days": train_days, "validation_days": validation_days, "top_k": eval_top_k,
        "scheduled_dates": [day.strftime("%Y-%m-%d") for day in schedule], "retraining_counts": retraining_counts,
        "total_fit_seconds": round(sum(d["fit_seconds"] or 0.0 for d in decisions), 3),
        "daily_models": daily_models, "decisions": decisions, "summary": summary, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    report_path = run_dir / "report.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report, [log_path, alerts_path, daily_path, decisions_path, report_path]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for flag, default in [("--mode", "verification"), ("--start", None), ("--end", None), ("--strategy", DEFAULT_STRATEGY), ("--run-id", None), ("--output-dir", "results/replay"), ("--model-path", str(DEFAULT_MODEL_PATH)), ("--params-path", "params.yaml")]:
        parser.add_argument(flag, default=default)
    for flag, default in [("--interval-days", DEFAULT_INTERVAL_DAYS), ("--train-days", TRAIN_DAYS), ("--validation-days", VALIDATION_DAYS), ("--top-k", None)]:
        parser.add_argument(flag, type=int, default=default)
    args = parser.parse_args(argv)

    params = yaml.safe_load(Path(args.params_path).read_text(encoding="utf-8"))
    run_id = args.run_id or f"weekly-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{current_commit()[:7]}"
    report, files = run_weekly_replay(params, run_id, start=args.start, end=args.end, mode=args.mode, strategy=args.strategy, interval_days=args.interval_days, train_days=args.train_days, validation_days=args.validation_days, top_k=args.top_k, output_dir=args.output_dir, model_path=args.model_path)

    counts = report["retraining_counts"]
    print(f"Identifiant du rejeu : {run_id}")
    print(f"Echeances prevues : {counts['scheduled']} | entrainees : {counts['trained']} | acceptees : {counts['accepted']} | refusees : {counts['rejected']}")
    print(f"Modele initial : {report['initial_model_version'][:12]} -> final : {report['final_model_version'][:12]}")
    print(f"Bilan local : {files[-1]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
