"""Vérifie et archive un rejeu final (#28) sans relancer ni modifier le protocole figé (#27)."""
import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

from fraud_detection.final_replay import BUCKET, GCS_PREFIX, MODES, PROTOCOL_PATH, STRATEGIES, SUMMARY_NAME, load_protocol
from fraud_detection.scoring import compute_file_sha256

ARCHIVE_DIR = "archive"


class ArchiveCheckError(ValueError):
    pass


def run_prefix(mode, run_id):
    return f"{GCS_PREFIX}/{mode}/{run_id}"


def download_run(mode, run_id, destination):
    from google.cloud import storage

    prefix = run_prefix(mode, run_id) + "/"
    destination = Path(destination)
    count = 0
    for blob in storage.Client().bucket(BUCKET).list_blobs(prefix=prefix):
        relative = blob.name[len(prefix):]
        if not relative or relative.startswith(f"{ARCHIVE_DIR}/"):
            continue
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        blob.download_to_filename(str(target))
        count += 1
    if count == 0:
        raise ArchiveCheckError(f"Aucun fichier sous gs://{BUCKET}/{prefix}")
    return destination


def check_same_payments(run_root, protocol, mode):
    """Les trois journaux doivent couvrir exactement les mêmes paiements, jour par jour."""
    period = protocol["periods"][mode]
    expected_days = pd.date_range(period["start"], period["end_excluded"], inclusive="left", tz="UTC")
    payments = {}
    for strategy in STRATEGIES:
        log = pd.read_csv(Path(run_root) / strategy / "scores.csv", usecols=["TRANSACTION_ID", "TX_DATETIME"])
        if log["TRANSACTION_ID"].duplicated().any():
            raise ArchiveCheckError(f"Un paiement est noté deux fois dans le journal {strategy}")
        days = pd.to_datetime(log["TX_DATETIME"], utc=True).dt.floor("D")
        missing_days = sorted(set(expected_days) - set(days))
        extra_days = sorted(set(days) - set(expected_days))
        if missing_days or extra_days:
            raise ArchiveCheckError(f"Le journal {strategy} ne couvre pas exactement la période : manquants {missing_days[:3]}, en trop {extra_days[:3]}")
        payments[strategy] = log.set_index("TRANSACTION_ID")["TX_DATETIME"].sort_index()

    reference = payments[STRATEGIES[0]]
    for strategy in STRATEGIES[1:]:
        other = payments[strategy]
        if not reference.index.equals(other.index):
            only_ref = len(reference.index.difference(other.index))
            only_other = len(other.index.difference(reference.index))
            raise ArchiveCheckError(f"Les paiements diffèrent entre {STRATEGIES[0]} et {strategy} : {only_ref} seulement dans {STRATEGIES[0]}, {only_other} seulement dans {strategy}")
        if not reference.equals(other):
            raise ArchiveCheckError(f"Les heures des paiements diffèrent entre {STRATEGIES[0]} et {strategy}")
    ids = reference.index.astype(str)
    return {
        "payments": int(len(reference)),
        "days": int(len(expected_days)),
        "first_day": expected_days[0].strftime("%Y-%m-%d"),
        "last_day": expected_days[-1].strftime("%Y-%m-%d"),
        "transaction_ids_sha256": hashlib.sha256("\n".join(ids).encode()).hexdigest(),
    }


def check_summaries(run_root, protocol, mode):
    summaries = {}
    for strategy in STRATEGIES:
        summary = json.loads((Path(run_root) / strategy / SUMMARY_NAME).read_text(encoding="utf-8"))
        if summary["strategy"] != strategy or summary["mode"] != mode:
            raise ArchiveCheckError(f"Le résumé {strategy} ne correspond pas à la stratégie ou au mode attendu")
        if summary["protocol_sha256"] != protocol["_sha256"]:
            raise ArchiveCheckError(f"Le rejeu {strategy} n'a pas utilisé le protocole archivé (empreinte {summary['protocol_sha256'][:12]})")
        if summary["initial_model_version"] != protocol["initial_model"]["sha256"]:
            raise ArchiveCheckError(f"Le rejeu {strategy} n'est pas parti de la forêt du protocole")
        summaries[strategy] = summary
    commits = {summary["commit"] for summary in summaries.values()}
    run_ids = {summary["run_id"] for summary in summaries.values()}
    if len(commits) != 1 or len(run_ids) != 1:
        raise ArchiveCheckError("Les trois rejeux doivent venir du même commit et de la même exécution")
    return summaries


def model_locations(run_root, mode, run_id, protocol):
    """Associe chaque version de modèle utilisée à l'endroit où la récupérer dans GCS (#31)."""
    prefix = f"gs://{BUCKET}/{run_prefix(mode, run_id)}"
    initial = protocol["initial_model"]["sha256"]
    locations = {initial: f"{prefix}/{ARCHIVE_DIR}/models/{initial}.joblib"}
    for strategy in STRATEGIES:
        for path in sorted((Path(run_root) / strategy / "candidates").glob("*.joblib")):
            locations[compute_file_sha256(path)] = f"{prefix}/{strategy}/candidates/{path.name}"

    used = {}
    for strategy in STRATEGIES:
        report = json.loads((Path(run_root) / strategy / "report.json").read_text(encoding="utf-8"))
        versions = []
        for row in report["daily_models"]:
            if row["model_version"] not in versions:
                versions.append(row["model_version"])
        missing = [version for version in versions if version not in locations]
        if missing:
            raise ArchiveCheckError(f"Version utilisée par {strategy} sans fichier archivé : {missing[0][:12]}")
        used[strategy] = [{"model_version": version, "first_day": next(row["day"] for row in report["daily_models"] if row["model_version"] == version), "location": locations[version]} for version in versions]
    return used


def build_manifest(run_root, mode, run_id, protocol, initial_model_path):
    if compute_file_sha256(initial_model_path) != protocol["initial_model"]["sha256"]:
        raise ArchiveCheckError("Le modèle de départ fourni n'est pas celui du protocole")
    summaries = check_summaries(run_root, protocol, mode)
    payments = check_same_payments(run_root, protocol, mode)
    models = model_locations(run_root, mode, run_id, protocol)
    prefix = f"gs://{BUCKET}/{run_prefix(mode, run_id)}"
    return {
        "run_id": run_id,
        "mode": mode,
        "commit": next(iter(summaries.values()))["commit"],
        "protocol_version": protocol["protocol_version"],
        "protocol_sha256": protocol["_sha256"],
        "protocol_location": f"{prefix}/{ARCHIVE_DIR}/final_replay.yaml",
        "labels_until": next(iter(summaries.values()))["labels_until"],
        "payments_check": payments,
        "strategies": {
            strategy: {
                "outputs": f"{prefix}/{strategy}/",
                "summary": {key: summaries[strategy][key] for key in ["transactions", "frauds", "alerts", "detected_frauds", "recall_at_k", "precision_at_k", "average_precision", "candidates_trained", "candidates_accepted", "candidates_rejected", "total_fit_seconds"]},
                "models_used": models[strategy],
            }
            for strategy in STRATEGIES
        },
    }


def manifest_markdown(manifest):
    check = manifest["payments_check"]
    lines = [
        f"Rejeu `{manifest['run_id']}` · commit `{manifest['commit']}` · protocole v{manifest['protocol_version']} (`{manifest['protocol_sha256'][:12]}`)",
        "",
        f"Les trois journaux couvrent les mêmes {check['payments']} paiements sur {check['days']} jours, du {check['first_day']} au {check['last_day']} (empreinte des identifiants `{check['transaction_ids_sha256'][:12]}`).",
        "",
        "| Stratégie | Sorties | Versions utilisées |",
        "| --- | --- | --- |",
    ]
    for strategy, entry in manifest["strategies"].items():
        versions = "<br>".join(f"{model['first_day']} : `{model['model_version'][:12]}`" for model in entry["models_used"])
        lines.append(f"| {strategy} | `{entry['outputs']}` | {versions} |")
    return "\n".join(lines)


def upload_archive(files, mode, run_id):
    from google.cloud import storage

    bucket = storage.Client().bucket(BUCKET)
    prefix = f"{run_prefix(mode, run_id)}/{ARCHIVE_DIR}"
    for local, name in files:
        # if_generation_match=0 empêche d'écraser une archive existante
        bucket.blob(f"{prefix}/{name}").upload_from_filename(str(local), if_generation_match=0)
    return f"gs://{BUCKET}/{prefix}/"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--mode", choices=MODES, default="comparison")
    parser.add_argument("--run-root", default=None, help="dossier local du rejeu ; sinon il est téléchargé depuis GCS")
    parser.add_argument("--protocol", default=str(PROTOCOL_PATH))
    parser.add_argument("--upload", action="store_true")
    args = parser.parse_args(argv)

    protocol = load_protocol(args.protocol)
    run_root = Path(args.run_root) if args.run_root else download_run(args.mode, args.run_id, Path("results/final-archive") / args.run_id)
    initial_model_path = Path(protocol["initial_model"]["path"])
    manifest = build_manifest(run_root, args.mode, args.run_id, protocol, initial_model_path)
    manifest_path = run_root / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(manifest_markdown(manifest))
    if args.upload:
        files = [(args.protocol, "final_replay.yaml"), (initial_model_path, f"models/{protocol['initial_model']['sha256']}.joblib"), (manifest_path, "manifest.json")]
        print(f"\nArchive : {upload_archive(files, args.mode, args.run_id)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
