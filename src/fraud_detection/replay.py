import pandas as pd

from fraud_detection.contracts import available_confirmations
from fraud_detection.prepare import make_features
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
    # (terminal_features applique ensuite tx_time - delay_days pour chaque paiement)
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
