"""Compare les trois stratégies du rejeu final (#29) et donne un verdict pour chaque cible SMART."""
import argparse
import json
from pathlib import Path

from fraud_detection.final_archive import ARCHIVE_DIR, run_prefix
from fraud_detection.final_replay import BUCKET, PROTOCOL_PATH, STRATEGIES, load_protocol

LABELS = {"fixed": "Fixe", "weekly": "Hebdomadaire", "alert": "Sur alerte"}
OUTPUT_PATH = Path("docs/resultats-finaux.md")


def download_manifest(run_id, mode="comparison", destination="results/final-results/manifest.json"):
    from google.cloud import storage

    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    storage.Client().bucket(BUCKET).blob(f"{run_prefix(mode, run_id)}/{ARCHIVE_DIR}/manifest.json").download_to_filename(str(destination))
    return destination


def evaluate_targets(manifest, protocol):
    """Cibles de l'objectif SMART 3, calculées à partir de la stratégie hebdomadaire."""
    criterion = protocol["success_criterion"]
    weekly = manifest["strategies"]["weekly"]["summary"]
    alert = manifest["strategies"]["alert"]["summary"]

    recall_target = {
        "name": "Rappel de la stratégie sur alerte",
        "rule": f"au moins {_percent(criterion['min_recall_ratio_vs_weekly'], 0)} du rappel hebdomadaire",
        "observed": alert["recall_at_k"],
    }
    if weekly["recall_at_k"] is None or weekly["recall_at_k"] == 0:
        recall_target.update(target=None, ratio=None, met=None, note="Non calculable : le rappel hebdomadaire vaut 0 ou n'existe pas, il n'y a pas de référence à comparer.")
    else:
        target = criterion["min_recall_ratio_vs_weekly"] * weekly["recall_at_k"]
        recall_target.update(target=target, ratio=alert["recall_at_k"] / weekly["recall_at_k"], met=alert["recall_at_k"] >= target, note=None)

    trained_target = {
        "name": "Candidats entraînés par la stratégie sur alerte",
        "rule": f"au moins {_percent(1 - criterion['max_trained_ratio_vs_weekly'], 0)} de candidats en moins que l'hebdomadaire",
        "observed": alert["candidates_trained"],
    }
    if weekly["candidates_trained"] == 0:
        trained_target.update(target=None, ratio=None, met=None, note="Non calculable : l'hebdomadaire n'a entraîné aucun candidat, la réduction n'a pas de sens.")
    else:
        target = criterion["max_trained_ratio_vs_weekly"] * weekly["candidates_trained"]
        trained_target.update(target=target, ratio=alert["candidates_trained"] / weekly["candidates_trained"], met=alert["candidates_trained"] <= target, note=None)

    verdicts = [recall_target["met"], trained_target["met"]]
    objective = None if None in verdicts else all(verdicts)
    return {"targets": [recall_target, trained_target], "objective_met": objective}


def _percent(value, digits=2):
    return "non calculable" if value is None else f"{value * 100:.{digits}f} %".replace(".", ",")


def _decimal(value, digits=4):
    return "non calculable" if value is None else f"{value:.{digits}f}".replace(".", ",")


def _number(value):
    return f"{value:,}".replace(",", " ")


def _seconds(value):
    minutes, seconds = divmod(round(value), 60)
    return f"{value:.0f} s" if minutes == 0 else f"{value:.0f} s ({minutes} min {seconds:02d} s)"


def _verdict(met):
    return "non calculable" if met is None else ("atteint" if met else "non atteint")


def results_markdown(manifest, protocol):
    evaluation = evaluate_targets(manifest, protocol)
    check = manifest["payments_check"]
    archive = f"gs://{BUCKET}/{run_prefix(manifest['mode'], manifest['run_id'])}/{ARCHIVE_DIR}/"
    recall_target, trained_target = evaluation["targets"]
    trained_limit = "non calculable" if trained_target["target"] is None else f"au plus {trained_target['target']:g}"
    lines = [
        "# Résultats finaux des trois stratégies",
        "",
        f"Objectif SMART 3 sur les 10 semaines finales : {_verdict(evaluation['objective_met'])}. Les verdicts par cible sont détaillés plus bas.",
        "",
        "## Période et données sources",
        "",
        f"- Paiements notés du {check['first_day']} au {check['last_day']} ({check['days']} jours), confirmations jusqu'au 1er octobre 2018 inclus.",
        f"- Les trois stratégies couvrent les mêmes {_number(check['payments'])} paiements (empreinte des identifiants `{check['transaction_ids_sha256'][:12]}`).",
        f"- Rejeu `{manifest['run_id']}`, commit `{manifest['commit']}`, protocole v{manifest['protocol_version']} (`{manifest['protocol_sha256'][:12]}`), tag `final-replay-v1`.",
        f"- Sorties et manifeste : `{archive}`. Formules du bilan : #18 (`fraud_detection.confirmed`).",
        "",
        "## Résultats par stratégie",
        "",
        "| Stratégie | Fraudes détectées | Recall@100 | Precision@100 | AP | Candidats entraînés | dont refusés | Temps total d'entraînement |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for strategy in STRATEGIES:
        summary = manifest["strategies"][strategy]["summary"]
        lines.append(
            f"| {LABELS[strategy]} | {_number(summary['detected_frauds'])} sur {_number(summary['frauds'])} | {_percent(summary['recall_at_k'])} | "
            f"{_percent(summary['precision_at_k'])} | {_decimal(summary['average_precision'])} | {summary['candidates_trained']} | "
            f"{summary['candidates_rejected']} | {_seconds(summary['total_fit_seconds'])} |"
        )
    lines += [
        "",
        f"Chaque stratégie émet {_number(manifest['strategies']['fixed']['summary']['alerts'])} alertes (100 par jour). Un candidat refusé compte comme un entraînement.",
        "",
        "## Objectif SMART 3 : sur alerte comparée à l'hebdomadaire",
        "",
        "| Cible | Règle | Cible chiffrée | Résultat | Verdict |",
        "| --- | --- | --- | --- | --- |",
        f"| {recall_target['name']} | {recall_target['rule']} | au moins {_percent(recall_target['target'])} | {_percent(recall_target['observed'])} "
        f"({_percent(recall_target['ratio'], 1)} de l'hebdomadaire) | {_verdict(recall_target['met'])} |",
        f"| {trained_target['name']} | {trained_target['rule']} | "
        f"{trained_limit} | {trained_target['observed']} | {_verdict(trained_target['met'])} |",
    ]
    alert = manifest["strategies"]["alert"]["summary"]
    if alert["candidates_trained"] == 0:
        lines += ["", "La stratégie sur alerte n'a entraîné aucun candidat : la règle de déclenchement ne s'est jamais activée, elle a donc gardé la forêt de départ pendant les 10 semaines, comme la stratégie fixe."]
    notes = [target["note"] for target in evaluation["targets"] if target["note"]]
    if notes:
        lines += ["", *[f"- {note}" for note in notes]]
    lines.append("")
    return "\n".join(lines), evaluation


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--manifest", help="manifest.json produit par l'archivage (#28)")
    source.add_argument("--run-id", help="rejeu archivé dans GCS")
    parser.add_argument("--protocol", default=str(PROTOCOL_PATH))
    parser.add_argument("--output", default=str(OUTPUT_PATH))
    args = parser.parse_args(argv)

    manifest_path = Path(args.manifest) if args.manifest else download_manifest(args.run_id)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    protocol = load_protocol(args.protocol)
    if manifest["protocol_sha256"] != protocol["_sha256"]:
        raise ValueError("Le manifeste ne vient pas du protocole figé")
    markdown, evaluation = results_markdown(manifest, protocol)
    Path(args.output).write_text(markdown, encoding="utf-8")
    print(markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
