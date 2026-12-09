import pandas as pd
def label_is_available(transaction_id, event_time, label_available_at, label, cutoff):
    if not transaction_id:
        raise ValueError("transaction_id est obligatoire")
    if type(label) is not int or label not in (0, 1):
        raise ValueError("label doit être 0 ou 1")
    for date in (event_time, label_available_at, cutoff):
        if date.tzinfo is None or date.utcoffset() is None:
            raise ValueError("Les dates doivent contenir un fuseau horaire")
    if label_available_at < event_time:
        raise ValueError("Un label ne peut pas précéder la transaction")
    # On attend la confirmation avant de rendre le label disponible
    return label_available_at <= cutoff
def label_is_available(transaction_id, event_time, label_available_at, label, cutoff):
    if not transaction_id:
        raise ValueError("transaction_id est obligatoire")
    if type(label) is not int or label not in (0, 1):
        raise ValueError("label doit être 0 ou 1")
    for date in (event_time, label_available_at, cutoff):
        if date.tzinfo is None or date.utcoffset() is None:
            raise ValueError("Les dates doivent contenir un fuseau horaire")
    if label_available_at < event_time:
        raise ValueError("Un label ne peut pas précéder la transaction")
    # On attend la confirmation avant de rendre le label disponible
    return label_available_at <= cutoff


def build_confirmations_table(transactions, delay_days=7):
    if delay_days < 0:
        raise ValueError("Le délai de confirmation doit être positif ou nul")
    required = {"TRANSACTION_ID", "TX_DATETIME", "TX_FRAUD"}
    if not required.issubset(transactions.columns):
        raise ValueError("Colonnes requises manquantes dans les transactions")

    tx_times = pd.to_datetime(transactions["TX_DATETIME"], utc=True)
    confirmations = pd.DataFrame({
        "TRANSACTION_ID": transactions["TRANSACTION_ID"].to_numpy(),
        "TX_FRAUD": transactions["TX_FRAUD"].astype(int).to_numpy(),
        "label_available_at": tx_times + pd.Timedelta(days=delay_days),
    })
    scoring_payments = transactions.drop(columns=["TX_FRAUD"]).copy()
    return scoring_payments, confirmations


def available_confirmations(confirmations, current_time):
    cutoff = pd.Timestamp(current_time)
    if cutoff.tzinfo is None or cutoff.utcoffset() is None:
        raise ValueError("L'heure simulée doit contenir un fuseau horaire")
    mask = confirmations["label_available_at"] <= cutoff
    return confirmations.loc[mask].reset_index(drop=True)
