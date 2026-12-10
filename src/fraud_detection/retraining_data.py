"""Choisit les paiements qui peuvent entraîner et valider un nouveau modèle à une date de décision."""
import json
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from fraud_detection.contracts import available_confirmations

# Même fenêtre pour la stratégie hebdomadaire et la stratégie sur alerte
TRAIN_DAYS = 28
VALIDATION_DAYS = 7


class InsufficientHistoryError(ValueError):
    pass


@dataclass
class RetrainingSplit:
    train: pd.DataFrame
    validation: pd.DataFrame
    info: dict = field(default_factory=dict)


def _utc(value):
    moment = pd.Timestamp(value)
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("La date de décision doit contenir un fuseau horaire")
    return moment.tz_convert("UTC")


def stack_feature_tables(*tables):
    """Assemble l'historique préparé avant le rejeu et les journées rejouées (#15)."""
    data = pd.concat(tables, ignore_index=True)
    if data["TRANSACTION_ID"].duplicated().any():
        raise ValueError("Un paiement apparaît dans deux tables de variables")
    return data


def _check_set(name, part):
    if part.empty:
        raise InsufficientHistoryError(f"Le jeu {name} est vide")
    if part["TX_FRAUD"].nunique() != 2:
        raise InsufficientHistoryError(f"Le jeu {name} doit contenir des fraudes et des paiements normaux")


def retraining_split(features, confirmations, decision_time, train_days=TRAIN_DAYS, validation_days=VALIDATION_DAYS):
    """Sépare les paiements confirmés en entraînement et validation.

    `features` contient TRANSACTION_ID, TX_DATETIME et les variables calculées comme au rejeu (#15).
    `confirmations` vient de build_confirmations_table (#14) : TRANSACTION_ID, TX_FRAUD, label_available_at.
    """
    if train_days <= 0 or validation_days <= 0:
        raise ValueError("Les fenêtres doivent compter au moins un jour")
    if not {"TRANSACTION_ID", "TX_DATETIME"}.issubset(features.columns):
        raise ValueError("Colonnes requises manquantes : TRANSACTION_ID, TX_DATETIME")
    decision = _utc(decision_time)

    data = features.drop(columns=["TX_FRAUD"], errors="ignore").copy()
    data["TX_DATETIME"] = pd.to_datetime(data["TX_DATETIME"], utc=True)
    # Un paiement après la décision n'existe pas encore
    data = data.loc[data["TX_DATETIME"] <= decision]
    if data.empty:
        raise InsufficientHistoryError("Aucun paiement avant la date de décision")

    # Seuls les labels déjà arrivés à la date de décision sont rattachés
    known = available_confirmations(confirmations, decision)[["TRANSACTION_ID", "TX_FRAUD", "label_available_at"]]
    data = data.merge(known, on="TRANSACTION_ID", how="left", validate="one_to_one")
    data["day"] = data["TX_DATETIME"].dt.floor("D")

    # Le dernier jour entièrement confirmé précède le premier jour où un label manque encore
    pending_days = data.loc[data["TX_FRAUD"].isna(), "day"]
    last_complete = pending_days.min() - pd.Timedelta(days=1) if not pending_days.empty else data["day"].max()
    validation_start = last_complete - pd.Timedelta(days=validation_days - 1)
    train_start = validation_start - pd.Timedelta(days=train_days)
    first_day = data["day"].min()
    if train_start < first_day:
        raise InsufficientHistoryError(
            f"Historique insuffisant : l'entraînement devrait commencer le {train_start:%Y-%m-%d}, "
            f"mais le premier paiement disponible date du {first_day:%Y-%m-%d}"
        )

    in_validation = (data["day"] >= validation_start) & (data["day"] <= last_complete)
    in_train = (data["day"] >= train_start) & (data["day"] < validation_start)
    columns = [name for name in data.columns if name != "day"]
    train = data.loc[in_train, columns].sort_values(["TX_DATETIME", "TRANSACTION_ID"]).reset_index(drop=True)
    validation = data.loc[in_validation, columns].sort_values(["TX_DATETIME", "TRANSACTION_ID"]).reset_index(drop=True)
    for name, part in [("entraînement", train), ("validation", validation)]:
        _check_set(name, part)
        part["TX_FRAUD"] = part["TX_FRAUD"].astype(int)
    if set(train["TRANSACTION_ID"]) & set(validation["TRANSACTION_ID"]):
        raise ValueError("Un paiement se trouve à la fois en entraînement et en validation")

    info = {
        "decision_time": decision.isoformat(),
        "train_start": train_start.strftime("%Y-%m-%d"),
        "train_end": (validation_start - pd.Timedelta(days=1)).strftime("%Y-%m-%d"),
        "validation_start": validation_start.strftime("%Y-%m-%d"),
        "validation_end": last_complete.strftime("%Y-%m-%d"),
        "train_payments": len(train),
        "train_frauds": int(train["TX_FRAUD"].sum()),
        "validation_payments": len(validation),
        "validation_frauds": int(validation["TX_FRAUD"].sum()),
        "excluded_unconfirmed_payments": int(data["TX_FRAUD"].isna().sum()),
    }
    return RetrainingSplit(train=train, validation=validation, info=info)


def save_split(split, folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    split.train.to_pickle(folder / "train.pkl")
    split.validation.to_pickle(folder / "validation.pkl")
    (folder / "split.json").write_text(json.dumps(split.info, indent=2) + "\n")
    return folder
