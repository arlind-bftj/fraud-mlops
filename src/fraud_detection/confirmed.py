from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score

from fraud_detection.contracts import available_confirmations
from fraud_detection.metrics import select_daily_alerts


def _utc_timestamp(value):
    moment = pd.Timestamp(value)
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("L'heure du bilan doit contenir un fuseau horaire")
    return moment.tz_convert("UTC")


def _with_day(records):
    records = records.copy()
    records["TX_DATETIME"] = pd.to_datetime(records["TX_DATETIME"], utc=True)
    records["day"] = records["TX_DATETIME"].dt.floor("D")
    return records


def confirmed_report(scores, confirmations, as_of, alerts=None, top_k=100):
    """Bilan des journées dont toutes les confirmations sont arrivées à `as_of`.

    `scores` est le journal du rejeu (#16), `alerts` les alertes retenues le soir
    même (#17) et `confirmations` la table des labels avec leur date d'arrivée (#14).
    """
    required = {"TRANSACTION_ID", "TX_DATETIME", "score"}
    if not required.issubset(scores.columns):
        raise ValueError("Colonnes requises manquantes : TRANSACTION_ID, TX_DATETIME, score")
    if scores["TRANSACTION_ID"].duplicated().any():
        raise ValueError("Une transaction apparaît deux fois dans le journal des scores")
    cutoff = _utc_timestamp(as_of)

    scored = _with_day(scores.drop(columns=["TX_FRAUD"], errors="ignore"))
    # On garde les alertes choisies au moment du score ; sinon on refait le classement de #17
    if alerts is None:
        alerts = select_daily_alerts(scored, top_k=top_k)
    alert_ids = set(alerts["TRANSACTION_ID"])
    if not alert_ids.issubset(set(scored["TRANSACTION_ID"])):
        raise ValueError("Une alerte ne figure pas dans le journal des scores")
    scored["alert"] = scored["TRANSACTION_ID"].isin(alert_ids)

    # On rattache seulement les confirmations déjà arrivées, par identifiant de paiement
    known = available_confirmations(confirmations, cutoff)[["TRANSACTION_ID", "TX_FRAUD"]]
    data = scored.merge(known, on="TRANSACTION_ID", how="left", validate="one_to_one")

    # Une journée entre dans le bilan seulement si tous ses paiements sont confirmés
    complete = data.groupby("day")["TX_FRAUD"].apply(lambda labels: labels.notna().all())
    confirmed_days = sorted(complete.index[complete])
    pending_days = sorted(complete.index[~complete])
    data = data.loc[data["day"].isin(confirmed_days)].copy()
    data["TX_FRAUD"] = data["TX_FRAUD"].astype(int)

    rows = []
    for day, transactions in data.groupby("day", sort=True):
        frauds = int(transactions["TX_FRAUD"].sum())
        alerts_count = int(transactions["alert"].sum())
        detected = int((transactions["alert"] & (transactions["TX_FRAUD"] == 1)).sum())
        rows.append({
            "day": day,
            "transactions": len(transactions),
            "frauds": frauds,
            "alerts": alerts_count,
            "detected_frauds": detected,
            "recall_at_k": detected / frauds if frauds else np.nan,
            "precision_at_k": detected / alerts_count if alerts_count else np.nan,
        })
    daily = pd.DataFrame(rows, columns=["day", "transactions", "frauds", "alerts", "detected_frauds", "recall_at_k", "precision_at_k"])

    frauds = int(daily["frauds"].sum())
    alerts_count = int(daily["alerts"].sum())
    detected = int(daily["detected_frauds"].sum())
    # Comme dans metrics.evaluate : on additionne les jours avant de diviser
    summary = {
        "as_of": cutoff.isoformat(),
        "confirmed_days": [day.strftime("%Y-%m-%d") for day in confirmed_days],
        "pending_days": [day.strftime("%Y-%m-%d") for day in pending_days],
        "transactions": len(data),
        "frauds": frauds,
        "alerts": alerts_count,
        "detected_frauds": detected,
        "recall_at_k": detected / frauds if frauds else None,
        "precision_at_k": detected / alerts_count if alerts_count else None,
        "average_precision": float(average_precision_score(data["TX_FRAUD"], data["score"])) if frauds else None,
    }
    return summary, daily


def confirmed_report_from_files(scores_log_path, confirmations, as_of, alerts_path=None, top_k=100):
    scores = pd.read_csv(scores_log_path)
    alerts = pd.read_csv(alerts_path) if alerts_path is not None and Path(alerts_path).exists() else None
    return confirmed_report(scores, confirmations, as_of, alerts=alerts, top_k=top_k)
