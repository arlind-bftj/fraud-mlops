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


def main():
    params = yaml.safe_load(Path("params.yaml").read_text())
    prepared = Path("data/prepared")
    manifest = json.loads((prepared / "manifest.json").read_text())
    if any(params[key] != value for key, value in manifest["params"].items()):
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

    Path("models").mkdir(exist_ok=True)
    artifact = {"model": models[selected], "features": features, "params": params, "selected_model": selected, "validation": validation_results, "training_seconds": training_seconds}
    joblib.dump(artifact, "models/baseline.joblib")


if __name__ == "__main__":
    main()
