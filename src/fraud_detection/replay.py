import argparse
from pathlib import Path

import pandas as pd
import yaml

from fraud_detection.contracts import available_confirmations, build_confirmations_table
from fraud_detection.metrics import select_daily_alerts
from fraud_detection.prepare import load_data, make_features
from fraud_detection.scoring import DEFAULT_MODEL_PATH, get_scorer
from fraud_detection.train import build_feature_sets


def replay_day_features(history_payments, confirmations, day, params):
    day_start = pd.Timestamp(day)
    if day_start.tzinfo is None or day_start.utcoffset() is None:
        day_start = day_start.tz_localize("UTC")
    else:
        day_start = day_start.tz_convert("UTC")
    day_end = day_start + pd.Timedelta(days=1)

    # On garde uniquement les paiements survenus avant la fin de la journée rejouée
    payments = history_payments.copy()
    payments["TX_DATETIME"] = pd.to_datetime(payments["TX_DATETIME"], utc=True)
    visible_payments = (
        payments.loc[payments["TX_DATETIME"] < day_end]
        .sort_values(["TX_DATETIME", "TRANSACTION_ID"])
        .reset_index(drop=True)
    )

    if visible_payments.empty:
        return pd.DataFrame(columns=["TRANSACTION_ID", "TX_DATETIME"])

    # On rattache uniquement les labels confirmés au plus tard à la fin de la journée
    confirmed = available_confirmations(confirmations, day_end)[["TRANSACTION_ID", "TX_FRAUD"]]
    merged = visible_payments.drop(columns=["TX_FRAUD"], errors="ignore").merge(
        confirmed, on="TRANSACTION_ID", how="left"
    )
    merged["TX_FRAUD"] = merged["TX_FRAUD"].fillna(0).astype(int)

    raw_features = make_features(
        merged,
        params["history_windows_days"],
        params.get("terminal_windows_days"),
        params["label_delay_days"],
        params.get("amount_ratios", False),
    )
    feature_columns = build_feature_sets(list(raw_features.columns))["terminal_ratios"]

    day_mask = (merged["TX_DATETIME"] >= day_start) & (merged["TX_DATETIME"] < day_end)
    result = pd.concat(
        [
            merged.loc[day_mask, ["TRANSACTION_ID", "TX_DATETIME"]],
            raw_features.loc[day_mask, feature_columns],
        ],
        axis=1,
    ).reset_index(drop=True)
    return result


def score_day_transactions(day_features, scorer=None, model_path=DEFAULT_MODEL_PATH):
    if scorer is None:
        scorer = get_scorer(model_path)
    if day_features.empty:
        return pd.DataFrame(columns=["TRANSACTION_ID", "TX_DATETIME", "score", "model_version"])

    rows = []
    for row in day_features.to_dict(orient="records"):
        feature_dict = {name: row[name] for name in scorer.features}
        prediction = scorer.score(feature_dict)
        rows.append({
            "TRANSACTION_ID": row["TRANSACTION_ID"],
            "TX_DATETIME": pd.to_datetime(row["TX_DATETIME"], utc=True).isoformat(),
            "score": float(prediction["score"]),
            "model_version": prediction["model_version"],
        })
    return pd.DataFrame(rows)


def replay_score_log_path(output_dir, run_id, strategy):
    return Path(output_dir) / str(run_id) / str(strategy) / "scores.csv"


def record_day_scores(day_scores, strategy, run_id, output_dir="results/replay"):
    log_path = replay_score_log_path(output_dir, run_id, strategy)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    incoming = day_scores.copy()
    if not incoming.empty:
        incoming["TX_DATETIME"] = pd.to_datetime(incoming["TX_DATETIME"], utc=True)
        incoming["strategy"] = str(strategy)
        incoming["run_id"] = str(run_id)

    columns = ["TRANSACTION_ID", "TX_DATETIME", "score", "model_version", "strategy", "run_id"]

    if log_path.exists():
        existing = pd.read_csv(log_path)
        if not existing.empty:
            existing["TX_DATETIME"] = pd.to_datetime(existing["TX_DATETIME"], utc=True)
            if not incoming.empty:
                # Remplacer le résultat d'une même journée lors d'une relance
                replayed_days = set(incoming["TX_DATETIME"].dt.floor("D").unique())
                existing = existing.loc[~existing["TX_DATETIME"].dt.floor("D").isin(replayed_days)]
            combined = pd.concat([existing, incoming], ignore_index=True)
        else:
            combined = incoming
    else:
        combined = incoming

    if combined.empty:
        combined = pd.DataFrame(columns=columns)
    else:
        combined = combined[columns].sort_values(["TX_DATETIME", "TRANSACTION_ID"]).reset_index(drop=True)
        combined["TX_DATETIME"] = combined["TX_DATETIME"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    combined.to_csv(log_path, index=False)
    return log_path


def run_replay_day(history_payments, confirmations, day, params, strategy="fixed", run_id="default", output_dir="results/replay", scorer=None, model_path=DEFAULT_MODEL_PATH):
    day_features = replay_day_features(history_payments, confirmations, day, params)
    day_scores = score_day_transactions(day_features, scorer=scorer, model_path=model_path)
    log_path = record_day_scores(day_scores, strategy=strategy, run_id=run_id, output_dir=output_dir)
    # Garder les confirmations disponibles à la fin de la journée rejouée (#14)
    day_end = pd.Timestamp(day)
    if day_end.tzinfo is None or day_end.utcoffset() is None:
        day_end = day_end.tz_localize("UTC")
    else:
        day_end = day_end.tz_convert("UTC")
    day_end = day_end + pd.Timedelta(days=1)
    confirmed_now = available_confirmations(confirmations, day_end)
    return {"scores": day_scores, "log_path": log_path, "confirmations": confirmed_now}


def generate_daily_alerts(scores_log_path, top_k=100, alerts_output_path=None):
    scores_df = pd.read_csv(scores_log_path)
    alerts = select_daily_alerts(scores_df, top_k=top_k)
    if not alerts.empty:
        alerts["day"] = alerts["day"].dt.strftime("%Y-%m-%d")
        alerts["TX_DATETIME"] = pd.to_datetime(alerts["TX_DATETIME"], utc=True).dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    if alerts_output_path is not None:
        out_path = Path(alerts_output_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        alerts.to_csv(out_path, index=False)
    return alerts


def main(argv=None):
    parser = argparse.ArgumentParser(description="Rejouer et scorer une journée de paiements")
    parser.add_argument("--day", default="2018-07-03")
    parser.add_argument("--strategy", default="fixed")
    parser.add_argument("--run-id", default="default")
    parser.add_argument("--output-dir", default="results/replay")
    parser.add_argument("--model-path", default=str(DEFAULT_MODEL_PATH))
    parser.add_argument("--params-path", default="params.yaml")
    args = parser.parse_args(argv)

    params = yaml.safe_load(Path(args.params_path).read_text())
    next_day = (pd.Timestamp(args.day) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    raw_data, _ = load_data(params, end_date=next_day)
    payments, confirmations = build_confirmations_table(raw_data, delay_days=params["label_delay_days"])

    result = run_replay_day(
        payments,
        confirmations,
        args.day,
        params,
        strategy=args.strategy,
        run_id=args.run_id,
        output_dir=args.output_dir,
        model_path=args.model_path,
    )
    print(f"{len(result['scores'])} paiements scorés -> {result['log_path']}")


if __name__ == "__main__":
    main()
