import hashlib
import json
from pathlib import Path

import matplotlib
import pandas as pd

from fraud_detection.metrics import evaluate

matplotlib.use("Agg")
import matplotlib.pyplot as plt


SCENARIOS = {1: "Montant élevé", 2: "Terminal compromis", 3: "Client compromis"}


def label_errors(data, history, top_k, delay_days):
    data = data.copy()
    day = data["TX_DATETIME"].dt.floor("D")
    ranked = data.sort_values(["score", "TRANSACTION_ID"], ascending=[False, True])
    alerts = ranked.groupby(day).head(top_k)["TRANSACTION_ID"]
    data["alert"] = data["TRANSACTION_ID"].isin(alerts)
    # On ne compte que les confirmations disponibles avant le paiement
    first_fraud = history.loc[history["TX_FRAUD"] == 1].groupby("TERMINAL_ID")["TX_DATETIME"].min()
    first_confirmation = first_fraud + pd.Timedelta(days=delay_days)
    data["terminal_known"] = data["TERMINAL_ID"].map(first_confirmation) <= data["TX_DATETIME"]
    return data


def main():
    baseline = Path("results/baseline")
    manifest = json.loads((baseline / "run.json").read_text())
    metrics = json.loads((baseline / "metrics.json").read_text())
    params = manifest["params"]
    frames = []
    for filename, expected_hash in manifest["sha256"].items():
        path = Path("data/raw") / manifest["revision"] / filename
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected_hash:
            raise ValueError(f"Le fichier {filename} ne correspond pas à la baseline")
        frames.append(pd.read_pickle(path))
    raw = pd.concat(frames, ignore_index=True)
    raw["TX_DATETIME"] = pd.to_datetime(raw["TX_DATETIME"], utc=True)
    raw["TERMINAL_ID"] = raw["TERMINAL_ID"].astype(int)
    predictions_path = Path("reports/predictions.csv.gz")
    predictions = pd.read_csv(predictions_path)
    predictions["TX_DATETIME"] = pd.to_datetime(predictions["TX_DATETIME"], utc=True)
    start = pd.Timestamp(params["test_start"], tz="UTC")
    end = pd.Timestamp(params["test_end"], tz="UTC")
    test = raw.loc[(raw["TX_DATETIME"] >= start) & (raw["TX_DATETIME"] < end)]
    # Le scénario sert seulement à expliquer les erreurs après le test
    columns = ["TRANSACTION_ID", "TX_DATETIME", "TX_FRAUD", "TX_AMOUNT", "TERMINAL_ID", "TX_FRAUD_SCENARIO"]
    data = test[columns].merge(predictions, on=["TRANSACTION_ID", "TX_DATETIME", "TX_FRAUD"], validate="one_to_one")
    if len(data) != len(test) or len(data) != len(predictions):
        raise ValueError("Les prédictions ne correspondent pas au test")
    summary, _ = evaluate(data, data["score"], params["top_k"])
    expected = metrics["test"][metrics["selected_model"]]
    for key in ["transactions", "frauds", "alerts", "detected_frauds"]:
        if summary[key] != expected[key]:
            raise ValueError("Les résultats ne correspondent pas à la baseline")
    data = label_errors(data, raw, params["top_k"], params["label_delay_days"])
    if "reference_score" in data:
        reference = data.assign(score=data["reference_score"])
        data["reference_alert"] = label_errors(reference, raw, params["top_k"], params["label_delay_days"])["alert"]
    frauds = data.loc[data["TX_FRAUD"] == 1]
    rows = []
    for scenario, group in frauds.groupby("TX_FRAUD_SCENARIO"):
        detected = int(group["alert"].sum())
        missed = group.loc[~group["alert"]]
        reference_detected = int(group["reference_alert"].sum()) if "reference_alert" in group else None
        rows.append({"scenario": int(scenario), "name": SCENARIOS[scenario], "frauds": len(group), "detected": detected, "reference_detected": reference_detected, "missed": len(missed), "recall": detected / len(group), "missed_with_known_terminal": int(missed["terminal_known"].sum())})
    table = pd.DataFrame(rows)
    false_alerts = data.loc[data["alert"] & (data["TX_FRAUD"] == 0)]
    result = {"period_start": params["test_start"], "period_end_excluded": params["test_end"], "top_k": params["top_k"], "label_delay_days": params["label_delay_days"], "scenarios": rows, "false_alerts": len(false_alerts), "missed_frauds": int(table["missed"].sum()), "legitimate_with_known_terminal": int(data.loc[data["TX_FRAUD"] == 0, "terminal_known"].sum()), "baseline_manifest_sha256": hashlib.sha256((baseline / "run.json").read_bytes()).hexdigest(), "predictions_sha256": hashlib.sha256(predictions_path.read_bytes()).hexdigest(), "diagnose_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    folder = Path("results/diagnosis")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "summary.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    figure, axis = plt.subplots(figsize=(9, 4))
    axis.barh(table["name"], table["detected"], label="Détectées", color="#15803d")
    axis.barh(table["name"], table["missed"], left=table["detected"], label="Manquées", color="#d97706")
    for position, row in table.iterrows():
        axis.text(row["frauds"] + 8, position, f'{row["detected"]}/{row["frauds"]}', va="center")
    axis.set_xlim(0, table["frauds"].max() * 1.2)
    axis.set_xlabel("Nombre de fraudes sur les 14 jours du test")
    axis.set_title(f"Fraudes détectées avec {params['top_k']} alertes par jour")
    axis.legend()
    figure.tight_layout()
    figure.savefig(folder / "errors.png", dpi=150)
    plt.close(figure)
    print(table.to_string(index=False))
    print(f"Fausses alertes : {len(false_alerts)}")


if __name__ == "__main__":
    main()
