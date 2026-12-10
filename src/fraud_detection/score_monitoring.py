"""Suit les scores du rejeu jour par jour, avant que les confirmations arrivent."""
import argparse
import json
from pathlib import Path

import matplotlib
import pandas as pd

from fraud_detection.scoring import DEFAULT_MODEL_PATH, FraudScorer

matplotlib.use("Agg")
import matplotlib.pyplot as plt

QUANTILES = {"q25": 0.25, "median": 0.5, "q75": 0.75}


def describe_scores(scores):
    scores = pd.Series(scores, dtype=float)
    if scores.empty:
        raise ValueError("Aucun score à résumer")
    summary = {name: float(scores.quantile(q)) for name, q in QUANTILES.items()}
    summary["payments"] = int(len(scores))
    return summary


def validation_reference(scorer, validation):
    # Même forêt, mêmes variables que le séminaire : c'est la période qui sert de référence
    scores = scorer.model.predict_proba(validation[list(scorer.features)])[:, scorer._fraud_class_index]
    reference = describe_scores(scores)
    times = pd.to_datetime(validation["TX_DATETIME"], utc=True)
    reference["period_start"] = times.min().strftime("%Y-%m-%d")
    reference["period_end"] = times.max().strftime("%Y-%m-%d")
    reference["model_version"] = scorer.model_version
    return reference


def daily_scores(score_log):
    log = score_log.copy()
    log["day"] = pd.to_datetime(log["TX_DATETIME"], utc=True).dt.floor("D")
    rows = []
    for day, group in log.groupby("day", sort=True):
        versions = sorted(group["model_version"].astype(str).unique())
        rows.append({"day": day, **describe_scores(group["score"]), "model_version": ",".join(versions)})
    return pd.DataFrame(rows)


def plot_daily_scores(daily, reference, path):
    versions = sorted({version for value in daily["model_version"] for version in value.split(",")})
    figure, axis = plt.subplots(figsize=(10, 4.5))
    axis.axhspan(reference["q25"], reference["q75"], color="#94a3b8", alpha=0.25, label="Validation : 25 % à 75 % des scores")
    axis.axhline(reference["median"], color="#475569", linestyle="--", linewidth=1.2, label="Validation : médiane")
    axis.fill_between(daily["day"], daily["q25"], daily["q75"], color="#1d4ed8", alpha=0.18, label="Rejeu : 25 % à 75 % des scores")
    axis.plot(daily["day"], daily["median"], color="#1d4ed8", marker="o", label="Rejeu : médiane du jour")
    axis.set_ylabel("Score de fraude")
    axis.set_ylim(0, max(daily["q75"].max(), reference["q75"]) * 1.3)
    first, last = daily["day"].min(), daily["day"].max()
    axis.set_title(f"Scores du rejeu du {first:%d.%m.%Y} au {last:%d.%m.%Y} comparés à la validation ({reference['period_start']} au {reference['period_end']})", fontsize=10)
    axis.text(0.01, 0.97, "Modèle " + ", ".join(version[:12] for version in versions), transform=axis.transAxes, va="top", fontsize=8, color="#475569")
    axis.legend(loc="upper right", fontsize=8)
    axis.grid(alpha=0.2)
    figure.autofmt_xdate()
    figure.tight_layout()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=150)
    plt.close(figure)


def run_monitoring(score_log_path, output_dir, model_path=DEFAULT_MODEL_PATH, validation_path="data/prepared/validation.pkl"):
    scorer = FraudScorer(model_path)
    reference = validation_reference(scorer, pd.read_pickle(validation_path))
    daily = daily_scores(pd.read_csv(score_log_path))
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    figure_path = output_dir / "score_monitoring.png"
    plot_daily_scores(daily, reference, figure_path)
    daily_path = output_dir / "score_monitoring_daily.csv"
    daily.assign(day=daily["day"].dt.strftime("%Y-%m-%d")).to_csv(daily_path, index=False)
    outside = daily.loc[(daily["median"] < reference["q25"]) | (daily["median"] > reference["q75"]), "day"]
    reference_path = output_dir / "score_monitoring_reference.json"
    reference_path.write_text(json.dumps({"reference": reference, "days_with_median_outside_reference": [day.strftime("%Y-%m-%d") for day in outside]}, indent=2) + "\n")
    return reference, daily, [figure_path, daily_path, reference_path]


BUCKET = "mlops-baftiju-bucket"
REPLAY_PREFIX = "fraud-mlops/replay"
MONITORING_PREFIX = "fraud-mlops/monitoring"


def download_score_log(run_id, destination):
    from google.cloud import storage

    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    storage.Client().bucket(BUCKET).blob(f"{REPLAY_PREFIX}/{run_id}/scores.csv").download_to_filename(str(destination))
    return destination


def upload_monitoring(files, replay_run_id, monitoring_id):
    from google.cloud import storage

    bucket = storage.Client().bucket(BUCKET)
    prefix = f"{MONITORING_PREFIX}/{replay_run_id}/{monitoring_id}"
    for path in files:
        # if_generation_match=0 empêche d'écraser une figure déjà archivée
        bucket.blob(f"{prefix}/{Path(path).name}").upload_from_filename(str(path), if_generation_match=0)
    return f"gs://{BUCKET}/{prefix}/"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay-run-id", required=True, help="identifiant du rejeu archivé dans GCS")
    parser.add_argument("--score-log", default=None, help="journal local ; sinon il est téléchargé depuis GCS")
    parser.add_argument("--monitoring-id", default=None, help="archiver la figure dans GCS sous cet identifiant")
    args = parser.parse_args(argv)

    output_dir = Path("results/monitoring") / args.replay_run_id
    score_log = Path(args.score_log) if args.score_log else download_score_log(args.replay_run_id, output_dir / "scores.csv")
    reference, daily, files = run_monitoring(score_log, output_dir)
    print(f"Rejeu suivi : {args.replay_run_id}")
    print(f"Référence validation : médiane {reference['median']:.4f}, 25 % à 75 % entre {reference['q25']:.4f} et {reference['q75']:.4f}")
    for row in daily.itertuples():
        print(f"{row.day:%Y-%m-%d} : médiane {row.median:.4f}, 25 % à 75 % entre {row.q25:.4f} et {row.q75:.4f}")
    print(f"Figure : {files[0]}")
    if args.monitoring_id:
        print(f"Archivé dans : {upload_monitoring(files, args.replay_run_id, args.monitoring_id)}")


if __name__ == "__main__":
    main()
