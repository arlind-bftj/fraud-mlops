"""Règle simple de déclenchement d'alerte sur baisse de rappel (#25)."""
import argparse
import math
from pathlib import Path

import numpy as np
import pandas as pd

from fraud_detection.metrics import evaluate
from fraud_detection.scoring import DEFAULT_MODEL_PATH, FraudScorer
from fraud_detection.validate_candidate import _score_payments

DEFAULT_WINDOW_DAYS = 7
DEFAULT_DROP_THRESHOLD = 0.05
DEFAULT_COOLDOWN_DAYS = 7
DEFAULT_TOP_K = 100
DEFAULT_VALIDATION_PATH = Path("data/prepared/validation.pkl")
FLOAT_TOLERANCE = 1e-12


def _utc_day(value):
    moment = pd.Timestamp(value)
    moment = moment.tz_localize("UTC") if moment.tzinfo is None or moment.utcoffset() is None else moment.tz_convert("UTC")
    return moment.floor("D")


def _validate_ratio(name, value):
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, float, np.integer, np.floating)):
        raise ValueError(f"{name} doit être un nombre entre 0 et 1")
    numeric = float(value)
    if not math.isfinite(numeric) or numeric < 0.0 or numeric > 1.0:
        raise ValueError(f"{name} doit être compris entre 0 et 1")
    return numeric


def _validate_int(name, value, minimum):
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name} doit être un entier supérieur ou égal à {minimum}")
    return value


def _prepare_daily(confirmed_daily):
    if not isinstance(confirmed_daily, pd.DataFrame):
        raise ValueError("confirmed_daily doit être un DataFrame pandas")
    required = {"day", "frauds", "detected_frauds"}
    if not required.issubset(confirmed_daily.columns):
        raise ValueError("Colonnes requises manquantes : day, frauds, detected_frauds")
    if confirmed_daily.empty:
        return pd.DataFrame(columns=["day", "frauds", "detected_frauds"])

    daily = confirmed_daily[["day", "frauds", "detected_frauds"]].copy()
    daily["day"] = daily["day"].map(_utc_day)
    if daily["day"].duplicated().any():
        raise ValueError("Une journée apparaît plusieurs fois dans le bilan confirmé")

    frauds = pd.to_numeric(daily["frauds"], errors="raise")
    detected = pd.to_numeric(daily["detected_frauds"], errors="raise")
    if (frauds < 0).any() or (detected < 0).any() or (detected > frauds).any():
        raise ValueError("Les comptes de fraudes et de détections doivent être positifs et cohérents")

    daily["frauds"] = frauds.astype(int)
    daily["detected_frauds"] = detected.astype(int)
    return daily.sort_values("day", kind="mergesort").reset_index(drop=True)


def evaluate_retrain_trigger(
    reference_recall,
    confirmed_daily,
    last_retrain_date=None,
    last_retrain_id=None,
    window_days=DEFAULT_WINDOW_DAYS,
    drop_threshold=DEFAULT_DROP_THRESHOLD,
    cooldown_days=DEFAULT_COOLDOWN_DAYS,
):
    reference_recall = _validate_ratio("reference_recall", reference_recall)
    drop_threshold = _validate_ratio("drop_threshold", drop_threshold)
    window_days = _validate_int("window_days", window_days, minimum=1)
    cooldown_days = _validate_int("cooldown_days", cooldown_days, minimum=0)
    daily = _prepare_daily(confirmed_daily)

    retrain_day = _utc_day(last_retrain_date) if last_retrain_date is not None else None
    confirmed_days_available = int(len(daily))
    confirmed_days_since_retrain = int((daily["day"] >= retrain_day).sum()) if retrain_day is not None else None

    result = {
        "should_retrain": False,
        "reason": "",
        "reference_recall": reference_recall,
        "recall_7d": None,
        "recall_drop": None,
        "drop_threshold": drop_threshold,
        "window_days_required": window_days,
        "cooldown_days_required": cooldown_days,
        "confirmed_days_available": confirmed_days_available,
        "confirmed_days_since_retrain": confirmed_days_since_retrain,
        "last_retrain_date": None if retrain_day is None else retrain_day.strftime("%Y-%m-%d"),
        "last_retrain_id": None if last_retrain_id is None else str(last_retrain_id),
        "window_start": None,
        "window_end": None,
        "window_frauds": None,
        "window_detected_frauds": None,
    }

    # on bloque toute nouvelle alerte tant que le modele recent na pas 7 jours confirmes complets
    if retrain_day is not None and confirmed_days_since_retrain < cooldown_days:
        result["reason"] = "cooldown_active"
        return result

    if confirmed_days_available < window_days:
        result["reason"] = "insufficient_confirmed_days"
        return result

    window = daily.tail(window_days)
    frauds = int(window["frauds"].sum())
    detected = int(window["detected_frauds"].sum())
    result["window_start"] = window["day"].iloc[0].strftime("%Y-%m-%d")
    result["window_end"] = window["day"].iloc[-1].strftime("%Y-%m-%d")
    result["window_frauds"] = frauds
    result["window_detected_frauds"] = detected

    if frauds == 0:
        result["reason"] = "no_fraud_in_window"
        return result

    recall_7d = detected / frauds
    recall_drop = reference_recall - recall_7d
    result["recall_7d"] = recall_7d
    result["recall_drop"] = recall_drop

    # en binaire 0.75 - 0.70 depasse 0.05 de 4e-17, on evite de declencher sur la frontiere exacte
    is_drop = recall_drop > drop_threshold and not math.isclose(recall_drop, drop_threshold, rel_tol=0.0, abs_tol=FLOAT_TOLERANCE)
    if is_drop:
        result["should_retrain"] = True
        result["reason"] = "recall_drop"
    else:
        result["reason"] = "within_threshold"
    return result


def compute_reference_recall(model=DEFAULT_MODEL_PATH, validation_path=DEFAULT_VALIDATION_PATH, top_k=DEFAULT_TOP_K):
    top_k = _validate_int("top_k", top_k, minimum=1)
    scorer = FraudScorer(model) if isinstance(model, (str, Path)) else model
    validation = pd.read_pickle(validation_path)

    scored = _score_payments(validation, scorer)
    summary, daily = evaluate(validation, scored["score"].to_numpy(), top_k)
    days = pd.to_datetime(validation["TX_DATETIME"], utc=True).dt.floor("D")

    return {
        "model_version": scorer.model_version,
        "validation_start": days.min().strftime("%Y-%m-%d"),
        "validation_end": days.max().strftime("%Y-%m-%d"),
        "days": int(len(daily)),
        "top_k": top_k,
        "transactions": int(summary["transactions"]),
        "frauds": int(summary["frauds"]),
        "alerts": int(summary["alerts"]),
        "detected_frauds": int(summary["detected_frauds"]),
        "reference_recall": summary["recall_at_k"],
        "precision_at_k": summary["precision_at_k"],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-path", default=str(DEFAULT_MODEL_PATH))
    parser.add_argument("--validation-path", default=str(DEFAULT_VALIDATION_PATH))
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    args = parser.parse_args(argv)

    ref = compute_reference_recall(model=args.model_path, validation_path=args.validation_path, top_k=args.top_k)
    trigger_below = ref["reference_recall"] - DEFAULT_DROP_THRESHOLD

    print(f"Modèle retenu : {ref['model_version'][:12]} ({args.model_path})")
    print(f"Validation : {ref['validation_start']} au {ref['validation_end']} ({ref['days']} jours)")
    print(f"Recall@{ref['top_k']} de référence : {ref['reference_recall']:.4f} ({ref['detected_frauds']}/{ref['frauds']} fraudes)")
    print(f"Règle : déclencher si rappel 7 j < {trigger_below:.4f} (baisse > {DEFAULT_DROP_THRESHOLD:.2f}) après {DEFAULT_COOLDOWN_DAYS} jours confirmés")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
