"""Compare un candidat et le modèle actif sur les mêmes paiements confirmés (#23)."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

import numpy as np
import pandas as pd

from fraud_detection.confirmed import confirmed_report
from fraud_detection.replay import score_day_transactions
from fraud_detection.scoring import DEFAULT_MODEL_PATH, FraudScorer, InvalidFeatureValueError, MissingFeaturesError

DEFAULT_TOP_K = 100
JOURNAL_PATH = Path("results/candidates/validation_journal.jsonl")


def _load_scorer(model):
    if isinstance(model, (str, Path)):
        return FraudScorer(model)
    for attr in ("features", "model_version", "score"):
        if not hasattr(model, attr):
            raise TypeError(f"Le modèle doit exposer l'attribut '{attr}'")
    return model


def _score_payments(payments, scorer):
    if payments.empty:
        return pd.DataFrame(columns=["TRANSACTION_ID", "TX_DATETIME", "score", "model_version"])
    missing = [name for name in scorer.features if name not in payments.columns]
    if missing:
        raise MissingFeaturesError(missing)
    if not isinstance(scorer, FraudScorer):
        return score_day_transactions(payments, scorer=scorer)

    ordered = {}
    for name in scorer.features:
        col = payments[name]
        if pd.api.types.is_bool_dtype(col) or (col.dtype == object and col.map(lambda v: isinstance(v, (bool, np.bool_))).any()):
            raise InvalidFeatureValueError(name, "boolean values are not allowed")
        try:
            values = col.to_numpy(dtype=float)
        except (TypeError, ValueError, OverflowError) as exc:
            raise InvalidFeatureValueError(name, str(exc)) from exc
        if not np.isfinite(values).all():
            raise InvalidFeatureValueError(name, "value must be finite")
        ordered[name] = values

    # meme probabilite que FraudScorer.score mais en un seul passage
    scores = scorer.model.predict_proba(pd.DataFrame(ordered, columns=list(scorer.features)))[:, scorer._fraud_class_index].astype(float)
    return pd.DataFrame({
        "TRANSACTION_ID": payments["TRANSACTION_ID"].to_numpy(),
        "TX_DATETIME": pd.to_datetime(payments["TX_DATETIME"], utc=True).dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "score": scores,
        "model_version": scorer.model_version,
    })


def _confirmations_table(validation, confirmations):
    required = {"TRANSACTION_ID", "TX_FRAUD", "label_available_at"}
    if confirmations is not None:
        if not required.issubset(confirmations.columns):
            raise ValueError("Colonnes manquantes dans confirmations : TRANSACTION_ID, TX_FRAUD, label_available_at")
        return confirmations
    if not required.issubset(validation.columns):
        raise ValueError("Fournir confirmations ou une validation avec TX_FRAUD et label_available_at")
    if not validation.empty and not isinstance(validation["label_available_at"].dtype, pd.DatetimeTZDtype):
        raise ValueError("Les dates de confirmation doivent contenir un fuseau horaire")
    return validation[list(required)].copy()


def validate_candidate(active_model, candidate_model, validation, decision_time, confirmations=None, top_k=DEFAULT_TOP_K, strategy=None, candidate_id=None, journal_path=JOURNAL_PATH):
    if type(top_k) is not int or top_k <= 0:
        raise ValueError("top_k doit être un entier positif")
    decision = pd.Timestamp(decision_time)
    if decision.tzinfo is None or decision.utcoffset() is None:
        raise ValueError("La date de décision doit contenir un fuseau horaire")
    decision = decision.tz_convert("UTC")

    if not {"TRANSACTION_ID", "TX_DATETIME"}.issubset(validation.columns):
        raise ValueError("Colonnes requises manquantes : TRANSACTION_ID, TX_DATETIME")
    if validation["TRANSACTION_ID"].duplicated().any():
        raise ValueError("Une transaction apparaît deux fois dans la validation")

    active, candidate = _load_scorer(active_model), _load_scorer(candidate_model)
    conf_table = _confirmations_table(validation, confirmations)

    # on retire les labels et les paiements futurs pour eviter toute fuite
    payments = validation.drop(columns=["TX_FRAUD", "label_available_at"], errors="ignore").copy()
    payments["TX_DATETIME"] = pd.to_datetime(payments["TX_DATETIME"], utc=True)
    payments = payments.loc[payments["TX_DATETIME"] <= decision].sort_values(["TX_DATETIME", "TRANSACTION_ID"]).reset_index(drop=True)

    active_summary, _ = confirmed_report(_score_payments(payments, active), conf_table, as_of=decision, top_k=top_k)
    candidate_summary, _ = confirmed_report(_score_payments(payments, candidate), conf_table, as_of=decision, top_k=top_k)

    active_recall, candidate_recall = active_summary["recall_at_k"], candidate_summary["recall_at_k"]
    if payments.empty:
        decision_label, reason = "unavailable", "Aucun paiement disponible dans la fenêtre de validation"
    elif not active_summary["confirmed_days"]:
        decision_label, reason = "unavailable", "Aucune journée entièrement confirmée à la date de décision"
    elif active_summary["frauds"] == 0 or active_recall is None or candidate_recall is None:
        decision_label, reason = "unavailable", "Aucune fraude confirmée sur la période de validation"
    elif candidate_recall >= active_recall:
        decision_label, reason = "accepted", "Rappel du candidat supérieur ou égal au modèle actif"
    else:
        decision_label, reason = "rejected", "Rappel du candidat inférieur au modèle actif"

    accepted = decision_label == "accepted"
    days = payments["TX_DATETIME"].dt.floor("D")
    entry = {
        "strategy": strategy,
        "candidate_id": candidate_id,
        "decision_time": decision.isoformat(),
        "validation_start": None if payments.empty else days.min().strftime("%Y-%m-%d"),
        "validation_end": None if payments.empty else days.max().strftime("%Y-%m-%d"),
        "confirmed_days": active_summary["confirmed_days"],
        "pending_days": active_summary["pending_days"],
        "top_k": top_k,
        "payments": active_summary["transactions"],
        "frauds": active_summary["frauds"],
        "active_model_version": active.model_version,
        "candidate_model_version": candidate.model_version,
        "active_recall_at_k": active_recall,
        "candidate_recall_at_k": candidate_recall,
        "active_alerts": active_summary["alerts"],
        "candidate_alerts": candidate_summary["alerts"],
        "accepted": accepted,
        "decision": decision_label,
        "selected_model_version": candidate.model_version if accepted else active.model_version,
        "reason": reason,
        "evaluated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    if journal_path is not None:
        path = Path(journal_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--active", default=str(DEFAULT_MODEL_PATH), help="chemin du modèle actif")
    parser.add_argument("--candidate", required=True, help="chemin du modèle candidat")
    parser.add_argument("--validation", required=True, help="table de validation (.pkl)")
    parser.add_argument("--decision", required=True, help="date de décision en UTC")
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    parser.add_argument("--strategy", default=None)
    parser.add_argument("--candidate-id", default=None)
    parser.add_argument("--journal", default=str(JOURNAL_PATH))
    args = parser.parse_args(argv)

    entry = validate_candidate(args.active, args.candidate, pd.read_pickle(args.validation), args.decision, top_k=args.top_k, strategy=args.strategy, candidate_id=args.candidate_id or Path(args.candidate).stem, journal_path=args.journal)
    print(f"Actif : {entry['active_model_version'][:12]} | Candidat : {entry['candidate_model_version'][:12]}")
    print(f"Recall@{entry['top_k']} actif : {entry['active_recall_at_k']} | candidat : {entry['candidate_recall_at_k']}")
    print(f"Décision : {entry['decision']} ({entry['reason']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
