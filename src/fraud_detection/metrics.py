import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score


def select_daily_alerts(records, top_k=100):
    if type(top_k) is not int or top_k <= 0:
        raise ValueError("top_k doit être un entier positif")
    required = {"TRANSACTION_ID", "TX_DATETIME", "score"}
    if not required.issubset(records.columns):
        raise ValueError("Colonnes requises manquantes : TRANSACTION_ID, TX_DATETIME, score")
    if records.empty:
        cols = list(records.columns) + (["day"] if "day" not in records.columns else [])
        return pd.DataFrame(columns=cols)

    ranked = records.copy()
    ranked["TX_DATETIME"] = pd.to_datetime(ranked["TX_DATETIME"], utc=True)
    ranked["day"] = ranked["TX_DATETIME"].dt.floor("D")
    # Pour chaque jour UTC, trier par score décroissant puis TRANSACTION_ID croissant
    ranked = ranked.sort_values(
        ["day", "score", "TRANSACTION_ID"],
        ascending=[True, False, True],
        kind="mergesort",
    )
    alerts = ranked.groupby("day", sort=True, group_keys=False).head(top_k).reset_index(drop=True)
    return alerts


def evaluate(data, scores, top_k):
    if type(top_k) is not int or top_k <= 0:
        raise ValueError("top_k doit être un entier positif")
    if data.empty or not data["TX_FRAUD"].isin([0, 1]).all():
        raise ValueError("Les données doivent contenir des labels 0 ou 1")
    scores = np.asarray(scores, dtype=float)
    if scores.ndim != 1 or len(scores) != len(data) or not np.isfinite(scores).all():
        raise ValueError("Il faut un score fini par transaction")

    ranked = data[["TX_DATETIME", "TRANSACTION_ID", "TX_FRAUD"]].copy()
    ranked["score"] = scores
    ranked["day"] = ranked["TX_DATETIME"].dt.floor("D")
    alerts_all = select_daily_alerts(ranked, top_k=top_k)
    alerts_by_day = {day: group for day, group in alerts_all.groupby("day", sort=False)}

    rows = []
    for day, transactions in ranked.groupby("day", sort=True):
        alerts = alerts_by_day.get(day, transactions.iloc[0:0])
        frauds = int(transactions["TX_FRAUD"].sum())
        detected = int(alerts["TX_FRAUD"].sum())
        rows.append({
            "day": day,
            "transactions": len(transactions),
            "frauds": frauds,
            "alerts": len(alerts),
            "detected_frauds": detected,
            "recall_at_k": detected / frauds if frauds else np.nan,
            "precision_at_k": detected / len(alerts),
        })

    daily = pd.DataFrame(rows)
    frauds = int(daily["frauds"].sum())
    alerts = int(daily["alerts"].sum())
    detected = int(daily["detected_frauds"].sum())
    # On additionne les fraudes avant de calculer le rappel global
    summary = {
        "recall_at_k": detected / frauds if frauds else None,
        "precision_at_k": detected / alerts,
        "average_precision": float(average_precision_score(data["TX_FRAUD"], scores)) if frauds else None,
        "transactions": len(data),
        "frauds": frauds,
        "alerts": alerts,
        "detected_frauds": detected,
    }
    return summary, daily
