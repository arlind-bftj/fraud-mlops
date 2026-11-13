import hashlib
import json
import platform
import subprocess
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

import joblib
import matplotlib
import numpy as np
import pandas as pd
import yaml
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from fraud_detection.metrics import evaluate

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def build_models(params):
    logistic = LogisticRegression(class_weight="balanced", random_state=params["seed"], **params["logistic_regression"])
    forest = RandomForestClassifier(class_weight="balanced_subsample", random_state=params["seed"], **params["random_forest"])
    return {"logistic_regression": make_pipeline(StandardScaler(), logistic), "random_forest": forest}


def plot_daily(daily, top_k, path):
    figure, axes = plt.subplots(2, 1, figsize=(10, 6), sharex=True)
    for name, rows in daily.groupby("model"):
        axes[0].plot(rows["day"], rows["recall_at_k"] * 100, marker="o", label=name)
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


def main():
    params = yaml.safe_load(Path("params.yaml").read_text())
    prepared = Path("data/prepared")
    manifest = json.loads((prepared / "manifest.json").read_text())
    if params != manifest["params"]:
        raise ValueError("Les paramètres ont changé relancer fraud_detection.prepare")
    features = manifest["features"]
    train = pd.read_pickle(prepared / "train.pkl")
    validation = pd.read_pickle(prepared / "validation.pkl")
    models = build_models(params)
    validation_results = {}
    training_seconds = {}
    for name, model in models.items():
        start = perf_counter()
        # La normalisation apprend uniquement sur la période d entraînement
        with threadpool_limits(limits=2):
            model.fit(train[features], train["TX_FRAUD"])
        training_seconds[name] = round(perf_counter() - start, 3)
        scores = model.predict_proba(validation[features])[:, 1]
        validation_results[name], _ = evaluate(validation, scores, params["top_k"])
        print(f"Validation {name} : {validation_results[name]}", flush=True)
    ranking = pd.DataFrame(validation_results).T.sort_values(["recall_at_k", "average_precision"], ascending=False)
    selected = ranking.index[0]
    print(f"Modèle retenu avant le test : {selected}", flush=True)

    # On ouvre le test après avoir choisi le modèle et on ne le réentraine pas
    test = pd.read_pickle(prepared / "test.pkl")
    model = models[selected]
    predictions = test[["TRANSACTION_ID", "TX_DATETIME", "TX_FRAUD"]].copy()
    predictions["score"] = model.predict_proba(test[features])[:, 1]
    predictions["model"] = selected
    predictions["label_available_at"] = test["TX_DATETIME"] + pd.Timedelta(days=params["label_delay_days"])
    test_results = {}
    daily_results = []
    scores_by_model = {selected: predictions["score"].to_numpy(), "random": np.random.default_rng(params["seed"]).random(len(test))}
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
    joblib.dump({"model": model, "features": features, "params": params, "selected_model": selected}, "models/baseline.joblib")
    predictions.to_csv("reports/predictions.csv.gz", index=False)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
