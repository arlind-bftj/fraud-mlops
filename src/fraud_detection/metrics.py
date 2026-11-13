import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score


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
    # Les identifiants départagent les scores égaux
    ranked = ranked.sort_values(["score", "TRANSACTION_ID"], ascending=[False, True])
    rows = []
    for day, transactions in ranked.groupby("day"):
        alerts = transactions.head(top_k)
        frauds = int(transactions["TX_FRAUD"].sum())
        detected = int(alerts["TX_FRAUD"].sum())
        rows.append({"day": day, "transactions": len(transactions), "frauds": frauds, "alerts": len(alerts), "detected_frauds": detected, "recall_at_k": detected / frauds if frauds else np.nan, "precision_at_k": detected / len(alerts)})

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
