"""Trace le rappel hebdomadaire et les tentatives de réentraînement depuis les journaux finaux (#30)."""
import argparse
from contextlib import nullcontext
import json
from pathlib import Path
import tempfile

import matplotlib

matplotlib.use("Agg")
from matplotlib.lines import Line2D
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from fraud_detection.final_archive import ARCHIVE_DIR, run_prefix
from fraud_detection.final_replay import BUCKET, PROTOCOL_PATH, STRATEGIES, load_protocol

DEFAULT_RUN_ID = "final-comparison-49097662762-1"
DEFAULT_OUTPUT_PNG = Path("results/final-results/weekly_recall.png")
DEFAULT_OUTPUT_SVG = Path("results/final-results/weekly_recall.svg")

LABELS = {"fixed": "Fixe", "weekly": "Hebdomadaire", "alert": "Sur alerte"}
STYLES = {
    "fixed": {"color": "#475569", "linestyle": "-", "marker": "o", "markersize": 6.4, "linewidth": 3.6, "zorder": 2},
    "alert": {"color": "#d97706", "linestyle": (0, (4, 5)), "marker": "s", "markersize": 4.4, "linewidth": 2.0, "zorder": 3},
    "weekly": {"color": "#1d4ed8", "linestyle": "-", "marker": "o", "markersize": 5.4, "linewidth": 2.2, "zorder": 4},
}
MONTHS_LONG = ("", "janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")
MONTHS_SHORT = ("", "janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")


def _utc_day(value):
    moment = pd.Timestamp(value)
    return (moment.tz_localize("UTC") if moment.tzinfo is None or moment.utcoffset() is None else moment.tz_convert("UTC")).floor("D")


def download_plot_logs(run_id, destination, mode="comparison"):
    """Télécharge uniquement daily.csv, decisions.jsonl et manifest.json du rejeu archivé."""
    from google.cloud import storage

    bucket = storage.Client().bucket(BUCKET)
    prefix, root = run_prefix(mode, run_id), Path(destination)

    for strategy in STRATEGIES:
        (root / strategy).mkdir(parents=True, exist_ok=True)
        for filename in ("daily.csv", "decisions.jsonl"):
            blob = bucket.blob(f"{prefix}/{strategy}/{filename}")
            if not blob.exists():
                raise FileNotFoundError(f"Fichier manquant dans GCS : gs://{BUCKET}/{blob.name}")
            blob.download_to_filename(str(root / strategy / filename))

    manifest_blob = bucket.blob(f"{prefix}/{ARCHIVE_DIR}/manifest.json")
    if manifest_blob.exists():
        (root / ARCHIVE_DIR).mkdir(parents=True, exist_ok=True)
        manifest_blob.download_to_filename(str(root / ARCHIVE_DIR / "manifest.json"))
    return root


def aggregate_weekly_recall(daily_df, start_date, n_weeks=10):
    """Calcule le rappel hebdomadaire agrégé par blocs de 7 jours UTC à partir de start_date."""
    if type(n_weeks) is not int or n_weeks <= 0:
        raise ValueError("n_weeks doit être un entier positif")
    if not {"day", "frauds", "detected_frauds"}.issubset(daily_df.columns):
        raise ValueError("Colonnes requises manquantes dans daily.csv : day, frauds, detected_frauds")

    start_ts = _utc_day(start_date)
    work = daily_df.copy()
    if work.empty:
        work["week_index"] = pd.Series(dtype=int)
    else:
        work["day_ts"] = pd.to_datetime(work["day"], utc=True).dt.floor("D")
        if work["day_ts"].duplicated().any():
            raise ValueError("Une journée apparaît deux fois dans daily.csv")
        work["offset_days"] = (work["day_ts"] - start_ts).dt.days
        work = work.loc[(work["offset_days"] >= 0) & (work["offset_days"] < n_weeks * 7)].copy()
        work["week_index"] = (work["offset_days"] // 7) + 1

    rows = []
    for week_index in range(1, n_weeks + 1):
        week_start = start_ts + pd.Timedelta(days=(week_index - 1) * 7)
        group = work.loc[work["week_index"] == week_index]
        frauds = int(group["frauds"].sum()) if not group.empty else 0
        detected = int(group["detected_frauds"].sum()) if not group.empty else 0
        alerts = int(group["alerts"].sum()) if ("alerts" in group.columns and not group.empty) else 0
        # on somme d'abord sur la semaine avant de diviser (jamais une moyenne des jours)
        recall = (detected / frauds) if frauds > 0 else np.nan
        rows.append({"week_index": week_index, "week_label": f"S{week_index}", "week_start": week_start.strftime("%Y-%m-%d"), "week_end": (week_start + pd.Timedelta(days=6)).strftime("%Y-%m-%d"), "days": int(len(group)), "frauds": frauds, "detected_frauds": detected, "alerts": alerts, "recall_at_k": recall})

    return pd.DataFrame(rows)


def extract_retraining_attempts(decisions_path, start_date, n_weeks=10, strategy=None):
    """Extrait les tentatives effectivement entraînées (trained=True) depuis decisions.jsonl."""
    if type(n_weeks) is not int or n_weeks <= 0:
        raise ValueError("n_weeks doit être un entier positif")

    start_ts = _utc_day(start_date)
    attempts = []
    for line in Path(decisions_path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        entry = json.loads(line)
        if entry.get("trained") is not True:
            continue

        # weekly note scheduled_date alors que alert utilise decision_date
        raw_date = entry.get("scheduled_date") or entry.get("decision_date") or entry.get("decision_time")
        if not raw_date:
            raise ValueError("Date de tentative manquante dans decisions.jsonl")

        day_ts = _utc_day(raw_date)
        offset_days = int((day_ts - start_ts).days)
        if 0 <= offset_days < n_weeks * 7:
            accepted = bool(entry.get("accepted"))
            attempts.append({"strategy": strategy or entry.get("strategy"), "date": day_ts.strftime("%Y-%m-%d"), "day_offset": offset_days, "week_index": (offset_days // 7) + 1, "x_pos": 1.0 + offset_days / 7.0, "accepted": accepted, "decision": entry.get("decision", "accepted" if accepted else "rejected")})

    attempts.sort(key=lambda item: (item["day_offset"], item["date"]))
    return attempts


def load_replay_weekly_data(run_dir, start_date, n_weeks=10, protocol=None):
    """Charge et agrège les journaux des trois stratégies depuis un dossier local."""
    root = Path(run_dir)
    if protocol is not None:
        for candidate in (root / ARCHIVE_DIR / "manifest.json", root / "manifest.json"):
            if candidate.is_file():
                if json.loads(candidate.read_text(encoding="utf-8")).get("protocol_sha256") != protocol["_sha256"]:
                    raise ValueError("Le manifeste ne vient pas du protocole figé")
                break

    weekly_by_strategy = {s: aggregate_weekly_recall(pd.read_csv(root / s / "daily.csv"), start_date, n_weeks=n_weeks) for s in STRATEGIES}
    attempts_by_strategy = {s: extract_retraining_attempts(root / s / "decisions.jsonl", start_date, n_weeks=n_weeks, strategy=s) for s in STRATEGIES}
    return weekly_by_strategy, attempts_by_strategy


def _attempt_legend_label(strategy, attempts):
    total = len(attempts)
    if total == 0:
        return f"{LABELS[strategy]} (0 tentative)"
    accepted = sum(1 for item in attempts if item["accepted"])
    kept = total - accepted
    return f"{LABELS[strategy]} ({total} {'tentative' if total == 1 else 'tentatives'} : {accepted} {'acceptée' if accepted <= 1 else 'acceptées'}, {kept} {'écartée' if kept <= 1 else 'écartées'})"


def format_weekly_summary(weekly_by_strategy, attempts_by_strategy):
    """Construit un résumé texte hebdomadaire pour le contrôle visuel des chiffres."""
    base = weekly_by_strategy["fixed"]
    header = "Sem | Période | Fraudes | Fixe | Hebdomadaire | Sur alerte | Tentatives"
    sep = "-" * len(header)
    lines = [header, sep]
    fmt = lambda det, tot, rec: f"{det}/{tot} (n/a)" if pd.isna(rec) else f"{det}/{tot} ({rec * 100:.2f} %)"

    for idx, week_row in base.iterrows():
        week_num = int(week_row["week_index"])
        cells = [fmt(int(weekly_by_strategy[s].iloc[idx]["detected_frauds"]), int(weekly_by_strategy[s].iloc[idx]["frauds"]), weekly_by_strategy[s].iloc[idx]["recall_at_k"]) for s in STRATEGIES]
        week_attempts = [f"{LABELS[s]} {it['date']} ({'acceptée' if it['accepted'] else 'écartée'})" for s in ("weekly", "alert") for it in attempts_by_strategy[s] if it["week_index"] == week_num]
        lines.append(f"{week_row['week_label']} | {week_row['week_start']}..{week_row['week_end']} | {int(week_row['frauds'])} | {' | '.join(cells)} | {', '.join(week_attempts) or '-'}")

    totals = [fmt(int(weekly_by_strategy[s]["detected_frauds"].sum()), int(weekly_by_strategy[s]["frauds"].sum()), (int(weekly_by_strategy[s]["detected_frauds"].sum()) / int(weekly_by_strategy[s]["frauds"].sum())) if int(weekly_by_strategy[s]["frauds"].sum()) > 0 else np.nan) for s in STRATEGIES]
    lines.extend([sep, f"Total | {len(base)} semaines | {int(base['frauds'].sum())} | {' | '.join(totals)} | -"])
    return "\n".join(lines)


def plot_weekly_recall(weekly_by_strategy, attempts_by_strategy, output_png, start_date, end_excluded, top_k=100, svg_path=None):
    """Trace les 3 courbes de rappel hebdomadaire et la piste des tentatives de réentraînement."""
    # end_excluded est exclu donc la periode affichee s'arrete la veille
    start_ts, end_ts = _utc_day(start_date), _utc_day(end_excluded) - pd.Timedelta(days=1)
    n_weeks = len(weekly_by_strategy["fixed"])

    fig, (ax_recall, ax_attempts) = plt.subplots(2, 1, figsize=(11.5, 6.8), sharex=True, gridspec_kw={"height_ratios": [4.0, 1.2], "hspace": 0.14})
    fig.patch.set_facecolor("white")

    for strategy in STRATEGIES:
        df = weekly_by_strategy[strategy]
        ax_recall.plot(df["week_index"], df["recall_at_k"] * 100.0, label=_attempt_legend_label(strategy, attempts_by_strategy[strategy]), **STYLES[strategy])

    # piste separee en bas pour lire chaque tentative meme si deux courbes se superposent
    ax_attempts.set_facecolor("#f8fafc")
    ax_attempts.axhline(1.0, color="#cbd5e1", linewidth=0.9, zorder=1)
    ax_attempts.axhline(0.0, color="#cbd5e1", linewidth=0.9, zorder=1)

    for strategy in ("weekly", "alert"):
        y_val = 1.0 if strategy == "weekly" else 0.0
        for item in attempts_by_strategy[strategy]:
            color, ls, alpha = ("#15803d", "-", 0.28) if item["accepted"] else ("#94a3b8", ":", 0.38)
            ax_recall.axvline(item["x_pos"], color=color, linestyle=ls, linewidth=1.1, alpha=alpha, zorder=1)
            ax_attempts.axvline(item["x_pos"], color=color, linestyle=ls, linewidth=1.1, alpha=alpha, zorder=1)
            if item["accepted"]:
                ax_attempts.scatter(item["x_pos"], y_val, marker="^", s=78, facecolor="#15803d", edgecolor="#0f172a", linewidth=0.8, zorder=4)
            else:
                ax_attempts.scatter(item["x_pos"], y_val, marker="o", s=58, facecolor="white", edgecolor="#64748b", linewidth=1.6, zorder=3)

    ax_recall.set_facecolor("white")
    ax_recall.set_ylim(0, 100)
    ax_recall.set_yticks([0, 20, 40, 60, 80, 100])
    ax_recall.set_yticklabels(["0 %", "20 %", "40 %", "60 %", "80 %", "100 %"], fontsize=9.5, color="#1e293b")
    ax_recall.set_ylabel(f"Recall@{top_k} hebdomadaire", fontsize=10.5, color="#0f172a", labelpad=8)
    ax_recall.grid(axis="y", color="#cbd5e1", linestyle="-", linewidth=0.7, alpha=0.55)
    ax_recall.grid(axis="x", color="#e2e8f0", linestyle="-", linewidth=0.5, alpha=0.5)

    ax_attempts.set_ylim(-0.65, 1.65)
    ax_attempts.set_yticks([0.0, 1.0])
    ax_attempts.set_yticklabels(["Sur alerte", "Hebdo."], fontsize=9.5, color="#1e293b")
    ax_attempts.set_ylabel("Tentatives", fontsize=9.5, color="#0f172a", labelpad=8)

    for ax in (ax_recall, ax_attempts):
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color("#94a3b8")
        ax.spines["bottom"].set_color("#94a3b8")

    ticks = list(range(1, n_weeks + 1))
    tick_labels = [f"S{w}\n{(start_ts + pd.Timedelta(days=(w - 1) * 7)).day} {MONTHS_SHORT[(start_ts + pd.Timedelta(days=(w - 1) * 7)).month]}" for w in ticks]
    ax_attempts.set_xlim(0.5, n_weeks + 0.5)
    ax_attempts.set_xticks(ticks)
    ax_attempts.set_xticklabels(tick_labels, fontsize=9, color="#1e293b")

    year_start = f" {start_ts.year}" if start_ts.year != end_ts.year else ""
    period_text = f"du {start_ts.day} {MONTHS_LONG[start_ts.month]}{year_start} au {end_ts.day} {MONTHS_LONG[end_ts.month]} {end_ts.year}"
    fig.suptitle("Évolution hebdomadaire du Recall@100 et tentatives de réentraînement", y=0.975, fontsize=13.5, fontweight="bold", color="#0f172a")
    fig.text(0.5, 0.925, f"Période {period_text} ({n_weeks} semaines)  |  Budget : {top_k} alertes / jour", ha="center", va="top", fontsize=10.5, color="#475569")

    ax_recall.legend(loc="lower center", bbox_to_anchor=(0.5, 1.02), ncol=3, frameon=False, fontsize=9.2, handlelength=2.4, columnspacing=1.3)
    marker_handles = [
        Line2D([0], [0], marker="^", color="none", markerfacecolor="#15803d", markeredgecolor="#0f172a", markersize=8, label="Tentative acceptée (modèle remplacé)"),
        Line2D([0], [0], marker="o", color="none", markerfacecolor="white", markeredgecolor="#64748b", markeredgewidth=1.6, markersize=7, label="Tentative écartée (modèle actif gardé)"),
    ]
    ax_attempts.legend(handles=marker_handles, loc="upper center", bbox_to_anchor=(0.5, -0.44), ncol=2, frameon=False, fontsize=9.2, columnspacing=2.0)

    fig.subplots_adjust(top=0.80, bottom=0.16, left=0.08, right=0.98, hspace=0.14)

    for path, dpi in [(Path(output_png), 300), *(([(Path(svg_path), None)] if svg_path is not None else []))]:
        path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(path, bbox_inches="tight", facecolor="white", **({"dpi": dpi} if dpi else {}))
    plt.close(fig)
    return Path(output_png)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--run-dir", help="dossier local contenant les journaux des trois stratégies")
    source.add_argument("--run-id", help="identifiant du rejeu archivé dans GCS")
    parser.add_argument("--mode", default="comparison")
    parser.add_argument("--protocol", default=str(PROTOCOL_PATH))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_PNG))
    parser.add_argument("--svg-output", default=str(DEFAULT_OUTPUT_SVG))
    parser.add_argument("--no-svg", action="store_true")
    parser.add_argument("--download-dir", default=None)
    parser.add_argument("--n-weeks", type=int, default=10)
    parser.add_argument("--start", default=None)
    parser.add_argument("--end", default=None)
    parser.add_argument("--top-k", type=int, default=None)
    args = parser.parse_args(argv)

    protocol = load_protocol(args.protocol)
    period = protocol["periods"][args.mode]
    start_date, end_excluded = args.start or period["start"], args.end or period["end_excluded"]
    top_k = args.top_k if args.top_k is not None else protocol["alerts_per_day"]
    svg_path = None if args.no_svg else args.svg_output

    if args.run_dir:
        weekly_by_strategy, attempts_by_strategy = load_replay_weekly_data(args.run_dir, start_date, n_weeks=args.n_weeks, protocol=protocol)
    else:
        ctx = nullcontext(args.download_dir) if args.download_dir else tempfile.TemporaryDirectory()
        with ctx as target_dir:
            run_root = download_plot_logs(args.run_id or DEFAULT_RUN_ID, target_dir, mode=args.mode)
            weekly_by_strategy, attempts_by_strategy = load_replay_weekly_data(run_root, start_date, n_weeks=args.n_weeks, protocol=protocol)

    plot_weekly_recall(weekly_by_strategy, attempts_by_strategy, args.output, start_date, end_excluded, top_k=top_k, svg_path=svg_path)
    print(format_weekly_summary(weekly_by_strategy, attempts_by_strategy))
    print(f"\nFigure PNG : {args.output}")
    if svg_path is not None:
        print(f"Figure SVG : {svg_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
