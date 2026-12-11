"""Entraîne un seul candidat sur les données autorisées (#21) et l'enregistre à côté de la forêt du séminaire."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

import joblib
import pandas as pd
import yaml
from sklearn.ensemble import RandomForestClassifier
from threadpoolctl import threadpool_limits

from fraud_detection.contracts import build_confirmations_table
from fraud_detection.retraining_data import TRAIN_DAYS, VALIDATION_DAYS, retraining_split, save_split, stack_feature_tables
from fraud_detection.scoring import DEFAULT_MODEL_PATH, FraudScorer, compute_file_sha256
from fraud_detection.verify_replay import current_commit

CANDIDATES_DIR = Path("models/candidates")
JOURNAL_PATH = Path("results/candidates/journal.jsonl")
BUCKET = "mlops-baftiju-bucket"
GCS_PREFIX = "fraud-mlops/candidates"


def seminar_features(base_model_path=DEFAULT_MODEL_PATH):
    base = FraudScorer(base_model_path)
    return list(base.features), base.model_version


def train_candidate(split, params, features, candidate_id, base_model_version=None, candidates_dir=CANDIDATES_DIR, journal_path=JOURNAL_PATH):
    candidates_dir = Path(candidates_dir)
    model_path = candidates_dir / f"{candidate_id}.joblib"
    if model_path.exists():
        raise FileExistsError(f"Le candidat {candidate_id} existe déjà : on ne remplace jamais un modèle enregistré")
    missing = [name for name in features if name not in split.train.columns]
    if missing:
        raise ValueError(f"Variables manquantes dans le jeu d'entraînement : {', '.join(missing)}")

    # Mêmes réglages que la forêt retenue au séminaire
    model = RandomForestClassifier(class_weight="balanced_subsample", random_state=params["seed"], **params["random_forest"])
    start = perf_counter()
    with threadpool_limits(limits=2):
        model.fit(split.train[features], split.train["TX_FRAUD"])
    fit_seconds = round(perf_counter() - start, 3)

    training = {
        "candidate_id": candidate_id,
        "decision_time": split.info["decision_time"],
        "train_start": split.info["train_start"],
        "train_end": split.info["train_end"],
        "validation_start": split.info["validation_start"],
        "validation_end": split.info["validation_end"],
        "train_payments": split.info["train_payments"],
        "train_frauds": split.info["train_frauds"],
        "fit_seconds": fit_seconds,
        "base_model_version": base_model_version,
        "commit": current_commit(),
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    candidates_dir.mkdir(parents=True, exist_ok=True)
    # Même format que models/baseline.joblib pour que FraudScorer (#6) puisse l'ouvrir
    joblib.dump({"model": model, "features": list(features), "params": params, "training": training}, model_path)

    entry = {**training, "model_path": str(model_path), "model_version": compute_file_sha256(model_path)}
    journal_path = Path(journal_path)
    journal_path.parent.mkdir(parents=True, exist_ok=True)
    with journal_path.open("a") as journal:
        journal.write(json.dumps(entry) + "\n")
    return entry


def upload_candidate(files, candidate_id):
    from google.cloud import storage

    bucket = storage.Client().bucket(BUCKET)
    prefix = f"{GCS_PREFIX}/{candidate_id}"
    for path in files:
        bucket.blob(f"{prefix}/{Path(path).name}").upload_from_filename(str(path), if_generation_match=0)
    return f"gs://{BUCKET}/{prefix}/"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--features", nargs="+", required=True, help="tables de variables (.pkl) : historique préparé et journées rejouées")
    parser.add_argument("--decision", required=True, help="date de décision en UTC, par exemple 2018-07-24T00:00:00Z")
    parser.add_argument("--train-days", type=int, default=TRAIN_DAYS)
    parser.add_argument("--validation-days", type=int, default=VALIDATION_DAYS)
    parser.add_argument("--candidate-id", default=None)
    parser.add_argument("--upload", action="store_true", help="archiver le candidat et son entrée de journal dans GCS")
    args = parser.parse_args(argv)

    params = yaml.safe_load(Path("params.yaml").read_text())
    tables = [pd.read_pickle(path) for path in args.features]
    data = stack_feature_tables(*tables)
    # Les labels passent par la table des confirmations (#14), jamais directement par les variables
    features_table, confirmations = build_confirmations_table(data, delay_days=params["label_delay_days"])
    split = retraining_split(features_table, confirmations, args.decision, train_days=args.train_days, validation_days=args.validation_days)

    features, base_version = seminar_features()
    candidate_id = args.candidate_id or f"candidate-{pd.Timestamp(args.decision):%Y%m%d}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"
    entry = train_candidate(split, params, features, candidate_id, base_model_version=base_version)
    split_dir = save_split(split, CANDIDATES_DIR / f"{candidate_id}-data")

    # Vérifie que le calcul de score ouvre bien le nouveau fichier
    scorer = FraudScorer(entry["model_path"])
    row = split.validation.iloc[0]
    check = scorer.score({name: row[name] for name in scorer.features})
    print(f"Candidat : {entry['model_path']}")
    print(f"Version du candidat : {entry['model_version']}")
    print(f"Entraînement : {entry['train_start']} au {entry['train_end']}, {entry['train_payments']} paiements dont {entry['train_frauds']} fraudes, ajusté en {entry['fit_seconds']} s")
    print(f"Validation réservée : {entry['validation_start']} au {entry['validation_end']}")
    print(f"Forêt du séminaire inchangée : {DEFAULT_MODEL_PATH} ({base_version})")
    print(f"Score de contrôle d'un paiement : {check['score']:.4f} avec la version {check['model_version'][:12]}")
    print(f"Journal : {JOURNAL_PATH}")
    if args.upload:
        entry_path = CANDIDATES_DIR / f"{candidate_id}.json"
        entry_path.write_text(json.dumps(entry, indent=2) + "\n")
        files = [entry["model_path"], entry_path, split_dir / "split.json"]
        print(f"Archivé dans : {upload_candidate(files, candidate_id)}")


if __name__ == "__main__":
    main()
