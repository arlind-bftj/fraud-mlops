import hashlib
import json
from pathlib import Path
from urllib.request import urlopen

import numpy as np
import pandas as pd
import yaml


DATA_REVISION = "6e67dbd0a3bfe0d7ec33abc4bce5f37cd4ff0d6a"
DATA_URL = f"https://raw.githubusercontent.com/Fraud-Detection-Handbook/simulated-data-raw/{DATA_REVISION}/data"

def load_data(params, end_date=None):
    folder = Path("data/raw") / DATA_REVISION
    folder.mkdir(parents=True, exist_ok=True)
    frames = []
    hashes = {}
    stop = end_date or params["test_end"]
    for day in pd.date_range(params["data_start"], stop, inclusive="left"):
        filename = f"{day:%Y-%m-%d}.pkl"
        path = folder / filename
        if not path.exists():
            print(f"Téléchargement {filename}", flush=True)
            with urlopen(f"{DATA_URL}/{filename}", timeout=60) as response:
                content = response.read()
            path.write_bytes(content)
        hashes[filename] = hashlib.sha256(path.read_bytes()).hexdigest()
        # On lit uniquement les fichiers de la version officielle fixée ci dessus
        frames.append(pd.read_pickle(path))
    data = pd.concat(frames, ignore_index=True)
    data["TX_DATETIME"] = pd.to_datetime(data["TX_DATETIME"], utc=True)
    data["CUSTOMER_ID"] = data["CUSTOMER_ID"].astype(int)
    data["TERMINAL_ID"] = data["TERMINAL_ID"].astype(int)
    columns = ["TRANSACTION_ID", "TX_DATETIME", "CUSTOMER_ID", "TERMINAL_ID", "TX_AMOUNT", "TX_FRAUD"]
    data = data[columns].sort_values(["TX_DATETIME", "TRANSACTION_ID"]).reset_index(drop=True)
    if data.isna().any().any() or data["TRANSACTION_ID"].duplicated().any():
        raise ValueError("Données manquantes ou transactions dupliquées")
    if not data["TX_FRAUD"].isin([0, 1]).all() or not np.isfinite(data["TX_AMOUNT"]).all():
        raise ValueError("Labels ou montants invalides")
    if (data["TX_AMOUNT"] < 0).any():
        raise ValueError("Montants négatifs")
    manifest = {"source": DATA_URL, "revision": DATA_REVISION, "sha256": hashes}
    return data, manifest


def terminal_features(data, windows, delay_days):
    if delay_days <= 0:
        raise ValueError("Le délai des confirmations doit être positif")
    features = pd.DataFrame(index=data.index)
    delay = pd.Timedelta(days=delay_days).to_timedelta64()
    for _, group in data.groupby("TERMINAL_ID"):
        group = group.sort_values(["TX_DATETIME", "TRANSACTION_ID"])
        times = group["TX_DATETIME"].dt.tz_localize(None).to_numpy()
        confirmed_until = times - delay
        end = np.searchsorted(times, confirmed_until, side="right")
        fraud_sum = np.concatenate(([0], group["TX_FRAUD"].cumsum().to_numpy()))
        for days in windows:
            # On prend seulement les paiements dont le label est déjà disponible
            start = np.searchsorted(times, confirmed_until - pd.Timedelta(days=days).to_timedelta64(), side="right")
            count = end - start
            frauds = fraud_sum[end] - fraud_sum[start]
            risk = np.divide(frauds, count, out=np.zeros(len(group)), where=count > 0)
            features.loc[group.index, f"terminal_count_{days}d"] = count
            features.loc[group.index, f"terminal_risk_{days}d"] = risk
    return features


def make_features(data, windows, terminal_windows=None, delay_days=7, amount_ratios=False):
    ordered = data.sort_values(["CUSTOMER_ID", "TX_DATETIME", "TRANSACTION_ID"]).copy()
    features = ordered[["TX_AMOUNT"]].copy()
    features["night"] = (ordered["TX_DATETIME"].dt.hour < 6).astype(int)
    features["weekend"] = (ordered["TX_DATETIME"].dt.dayofweek >= 5).astype(int)
    for days in windows:
        # On exclut le paiement actuel et les paiements simultanés
        history = ordered.groupby("CUSTOMER_ID").rolling(f"{days}D", on="TX_DATETIME", closed="left")["TX_AMOUNT"].agg(["count", "mean"])
        features[f"customer_count_{days}d"] = history["count"].fillna(0).to_numpy()
        features[f"customer_mean_{days}d"] = history["mean"].fillna(0).to_numpy()
        if amount_ratios:
            # Un historique vide donne un ratio nul
            mean = features[f"customer_mean_{days}d"].replace(0, np.nan)
            features[f"amount_ratio_{days}d"] = (ordered["TX_AMOUNT"] / mean).fillna(0)
    features = features.reindex(data.index)
    if terminal_windows:
        features = pd.concat([features, terminal_features(data, terminal_windows, delay_days)], axis=1)
    return features


def split_data(data, params):
    dates = {}
    for name in ["data_start", "train_start", "train_end", "validation_start", "validation_end", "test_start", "test_end"]:
        dates[name] = pd.Timestamp(params[name], tz="UTC")
    if list(dates.values()) != sorted(set(dates.values())):
        raise ValueError("Les périodes doivent être distinctes et chronologiques")
    delay = pd.Timedelta(days=params["label_delay_days"])
    if delay < pd.Timedelta(0):
        raise ValueError("Le délai des labels ne peut pas être négatif")
    if dates["train_end"] + delay > dates["validation_start"] or dates["validation_end"] + delay > dates["test_start"]:
        raise ValueError("Le délai des labels doit être respecté entre les périodes")
    if dates["train_start"] - dates["data_start"] < pd.Timedelta(days=max(params["history_windows_days"])):
        raise ValueError("Historique insuffisant avant l entraînement")
    if params.get("terminal_windows_days"):
        history_days = max(params["terminal_windows_days"]) + params["label_delay_days"]
        if dates["train_start"] - dates["data_start"] < pd.Timedelta(days=history_days):
            raise ValueError("Historique insuffisant pour les confirmations par terminal")
    splits = {}
    for name in ["train", "validation", "test"]:
        mask = (data["TX_DATETIME"] >= dates[f"{name}_start"]) & (data["TX_DATETIME"] < dates[f"{name}_end"])
        part = data.loc[mask].copy()
        if part.empty or part["TX_FRAUD"].nunique() != 2:
            raise ValueError(f"La période {name} doit contenir les deux classes")
        splits[name] = part
    return splits
    
def get_replay_period(params, mode="verification"):
    replay = params["replay"]
    if mode not in replay["modes"]:
        raise ValueError(f"Mode de rejeu inconnu : {mode}")
    period = replay["modes"][mode]
    start = pd.Timestamp(period["start"], tz="UTC")
    end = pd.Timestamp(period["end"], tz="UTC")
    data_start = pd.Timestamp(replay["data_start"], tz="UTC")
    observation_end = pd.Timestamp(replay["observation_end"], tz="UTC")
    delay = pd.Timedelta(days=params["label_delay_days"])

    if not (data_start < start < end):
        raise ValueError("Les bornes du rejeu doivent être chronologiques")
    if end + delay > observation_end:
        raise ValueError("La fin d'observation doit couvrir le délai des labels")

    return {
        "mode": mode,
        "data_start": data_start,
        "start": start,
        "end": end,
        "observation_end": observation_end,
        "days": (end - start).days,
    }

def main():
    params = yaml.safe_load(Path("params.yaml").read_text())
    data, manifest = load_data(params)
    features = make_features(data, params["history_windows_days"], params.get("terminal_windows_days"), params["label_delay_days"], params.get("amount_ratios", False))
    splits = split_data(data, params)
    folder = Path("data/prepared")
    folder.mkdir(parents=True, exist_ok=True)
    for name, part in splits.items():
        part = pd.concat([part, features.loc[part.index].drop(columns="TX_AMOUNT")], axis=1)
        part.to_pickle(folder / f"{name}.pkl")
        print(f"{name} : {len(part)} transactions et {part.TX_FRAUD.sum()} fraudes")
    manifest["params"] = {key: value for key, value in params.items() if key not in ["seed", "top_k", "validation_seeds", "logistic_regression", "random_forest"]}
    manifest["features"] = list(features.columns)
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    main()
