import hashlib
import json
import platform
import subprocess
from importlib.metadata import version
from pathlib import Path

import joblib
import matplotlib
import numpy as np
import pandas as pd

from fraud_detection.metrics import evaluate

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def plot_daily(daily, top_k, path):
    figure, axes = plt.subplots(2, 1, figsize=(10, 6), sharex=True)
    for name, rows in daily.groupby("model"):
        label = {"reference": "Forêt initiale", "random": "Tirage aléatoire"}.get(name, "Modèle retenu")
        axes[0].plot(rows["day"], rows["recall_at_k"] * 100, marker="o", label=label)
    axes[0].set_ylabel(f"Recall@{top_k} en %")
    axes[0].set_ylim(0, 100)
    axes[0].legend()
    axes[0].grid(alpha=0.2)
    counts = daily.drop_duplicates("day").sort_values("day")
    axes[1].bar(counts["day"], counts["frauds"], color="#64748b")
    axes[1].set_ylabel("Fraudes présentes")
    axes[1].set_xlabel("Journée simulée")
    figure.suptitle(f"Baseline fixe sur le test avec {top_k} alertes par jour")
    figure.autofmt_xdate()
    figure.tight_layout()
    figure.savefig(path, dpi=150)
    plt.close(figure)


def plot_comparison(results, selected, top_k, path):
    names = ["reference", selected]
    positions = np.arange(2)
    recall = [results[name]["recall_at_k"] * 100 for name in names]
    precision = [results[name]["precision_at_k"] * 100 for name in names]
    figure, axis = plt.subplots(figsize=(8, 4))
    bars = axis.bar(positions - 0.18, recall, width=0.36, label=f"Recall@{top_k}", color="#1d4ed8")
    axis.bar_label(bars, fmt="%.1f %%", padding=3)
    bars = axis.bar(positions + 0.18, precision, width=0.36, label=f"Precision@{top_k}", color="#15803d")
    axis.bar_label(bars, fmt="%.1f %%", padding=3)
    axis.set_xticks(positions, ["Forêt initiale", "Modèle retenu"])
    axis.set_ylim(0, 100)
    axis.set_ylabel("Pourcentage")
    axis.set_title(f"Même période de test et {top_k} alertes par jour")
    axis.legend()
    figure.tight_layout()
    figure.savefig(path, dpi=150)
    plt.close(figure)


def main():
    prepared = Path("data/prepared")
    manifest = json.loads((prepared / "manifest.json").read_text())
    artifact = joblib.load("models/baseline.joblib")
    params = artifact["params"]
    features = artifact["features"]
    selected = artifact["selected_model"]
    validation_results = artifact["validation"]
    training_seconds = artifact["training_seconds"]
    train = pd.read_pickle(prepared / "train.pkl")
    validation = pd.read_pickle(prepared / "validation.pkl")
    manifest["params"] = params
    manifest["features"] = features
    # On ouvre le test après avoir choisi le modèle et on ne le réentraine pas
    test = pd.read_pickle(prepared / "test.pkl")
    model = artifact["model"]
    predictions = test[["TRANSACTION_ID", "TX_DATETIME", "TX_FRAUD"]].copy()
    predictions["score"] = model.predict_proba(test[features])[:, 1]
    predictions["model"] = selected
    predictions["label_available_at"] = test["TX_DATETIME"] + pd.Timedelta(days=params["label_delay_days"])
    test_results = {}
    daily_results = []
    reference = joblib.load("models/reference.joblib")
    predictions["reference_score"] = reference["model"].predict_proba(test[reference["features"]])[:, 1]
    scores_by_model = {"reference": predictions["reference_score"].to_numpy(), selected: predictions["score"].to_numpy(), "random": np.random.default_rng(params["seed"]).random(len(test))}
    for name, scores in scores_by_model.items():
        test_results[name], daily = evaluate(test, scores, params["top_k"])
        daily["model"] = name
        daily_results.append(daily)
    daily = pd.concat(daily_results, ignore_index=True)
    counts = {}
    for name, data in {"train": train, "validation": validation, "test": test}.items():
        counts[name] = {"transactions": len(data), "frauds": int(data["TX_FRAUD"].sum()), "fraud_rate": float(data["TX_FRAUD"].mean())}
    results = {"selected_model": selected, "top_k": params["top_k"], "counts": counts, "validation": validation_results, "test": test_results, "training_seconds": training_seconds}
    folder = Path("results/baseline")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "metrics.json").write_text(json.dumps(results, indent=2, allow_nan=False) + "\n")
    daily.to_csv(folder / "daily.csv", index=False)
    plot_daily(daily, params["top_k"], folder / "recall.png")
    plot_comparison(test_results, selected, params["top_k"], folder / "comparison.png")
    manifest["python"] = platform.python_version()
    manifest["packages"] = {name: version(name) for name in ["numpy", "pandas", "scikit-learn", "matplotlib", "joblib", "PyYAML"]}
    git_revision = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True)
    manifest["git_head_at_run"] = git_revision.stdout.strip()
    git_status = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True, check=True)
    manifest["working_tree_dirty_at_run"] = bool(git_status.stdout.strip())
    source_files = list(Path("src/fraud_detection").glob("*.py")) + [Path("params.yaml"), Path("requirements-freeze.txt")]
    manifest["code_sha256"] = {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(source_files)}
    (folder / "run.json").write_text(json.dumps(manifest, indent=2) + "\n")
    Path("models").mkdir(exist_ok=True)
    Path("reports").mkdir(exist_ok=True)
    predictions.to_csv("reports/predictions.csv.gz", index=False)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
