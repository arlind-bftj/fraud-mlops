import json
from pathlib import Path
from time import perf_counter

import joblib
import pandas as pd
import yaml
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from fraud_detection.metrics import evaluate


def build_models(params):
    logistic = LogisticRegression(class_weight="balanced", random_state=params["seed"], **params["logistic_regression"])
    forest = RandomForestClassifier(class_weight="balanced_subsample", random_state=params["seed"], **params["random_forest"])
    return {"logistic_regression": make_pipeline(StandardScaler(), logistic), "random_forest": forest}


def build_feature_sets(features):
    customer = [name for name in features if not name.startswith(("terminal_", "amount_ratio_"))]
    ratios = [name for name in features if name.startswith("amount_ratio_")]
    terminal = [name for name in features if name.startswith("terminal_")]
    return {"customer": customer, "ratios": customer + ratios, "terminal": customer + terminal, "terminal_ratios": customer + terminal + ratios}


def main():
    params = yaml.safe_load(Path("params.yaml").read_text())
    prepared = Path("data/prepared")
    manifest = json.loads((prepared / "manifest.json").read_text())
    if any(params[key] != value for key, value in manifest["params"].items()):
        raise ValueError("Les paramètres ont changé relancer fraud_detection.prepare")
    features = manifest["features"]
    train = pd.read_pickle(prepared / "train.pkl")
    validation = pd.read_pickle(prepared / "validation.pkl")
    feature_sets = build_feature_sets(features)
    seeds = params.get("validation_seeds", [params["seed"]])
    if params["seed"] not in seeds:
        raise ValueError("La graine principale doit faire partie des graines de validation")
    validation_results = {}
    training_seconds = {}
    rows = []
    selected = None
    best_rank = (-1, -1)
    Path("models").mkdir(exist_ok=True)
    for algorithm in build_models(params):
        for feature_set, columns in feature_sets.items():
            name = f"{algorithm}_{feature_set}"
            scores_by_seed = []
            start = perf_counter()
            for seed in seeds:
                settings = dict(params, seed=seed)
                model = build_models(settings)[algorithm]
                with threadpool_limits(limits=2):
                    model.fit(train[columns], train["TX_FRAUD"])
                scores = model.predict_proba(validation[columns])[:, 1]
                summary, _ = evaluate(validation, scores, params["top_k"])
                rows.append({"candidate": name, "seed": seed, "features": len(columns), **summary})
                scores_by_seed.append(summary)
                if seed == params["seed"]:
                    kept_model = model
                    if name == "random_forest_customer":
                        joblib.dump({"model": model, "features": columns}, "models/reference.joblib")
            averages = pd.DataFrame(scores_by_seed).mean()
            validation_results[name] = averages.to_dict()
            training_seconds[name] = round(perf_counter() - start, 3)
            rank = (averages["recall_at_k"], averages["average_precision"])
            if rank > best_rank:
                best_rank = rank
                selected = name
                selected_model = kept_model
                selected_features = columns
            print(f"{name} : rappel moyen {rank[0]:.3f} et AP moyenne {rank[1]:.3f}", flush=True)
    print(f"Modèle retenu avant le test : {selected}", flush=True)
    artifact = {"model": selected_model, "features": selected_features, "params": params, "selected_model": selected, "validation": validation_results, "training_seconds": training_seconds}
    joblib.dump(artifact, "models/baseline.joblib")
    Path("results/experiments").mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv("results/experiments/validation.csv", index=False)


if __name__ == "__main__":
    main()
