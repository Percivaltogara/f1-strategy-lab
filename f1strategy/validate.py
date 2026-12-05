"""Back-test: does the model's best plan match what teams actually ran?

    python -m f1strategy.validate --year 2025 --gps Monza Bahrain Hungary
    python -m f1strategy.validate --year 2025 --all
    python -m f1strategy.validate --year 2026 --pre-race   # practice-only predictions
    python -m f1strategy.validate --year 2026 --quali      # qualifying estimator

Writes ``reports/validation-<year>.md`` (or ``prerace-validation-<year>.md``). A
plan "matches" when the model's number of stops and compound mix equal those of
the most common strategy raced.
"""

from __future__ import annotations

import argparse

import numpy as np
from pathlib import Path

from .data import estimate_pit_loss, representative_laps
from .degradation import can_plan, fit_degradation
from .report import _raced, md_table
from .simulate import best_plans, enumerate_plans
from .tracinginsights import ALIASES, load_race_ti

DEFAULT_2025 = ["Bahrain", "Japan", "Spain", "Silverstone", "Hungary", "Monza", "Abu Dhabi"]
LETTER = {"S": "SOFT", "M": "MEDIUM", "H": "HARD", "I": "INTERMEDIATE", "W": "WET"}


def _mix(plan: str) -> set:
    return set(plan.split("-"))


def validate(year: int, gps: list[str]):
    import pandas as pd

    rows = []
    for gp in gps:
        try:
            laps, meta = load_race_ti(year, gp)
        except SystemExit:
            continue
        models = fit_degradation(representative_laps(laps))
        raced = _raced(laps)
        top_raced = raced.index[0]
        row = {"Race": meta["event"].replace(" Grand Prix", " GP"),
               "Most common plan raced": f"{top_raced} ({raced.iloc[0]} drivers)"}
        if not can_plan(models):
            row.update({"Model's best plan": "not modelled (too little dry running)", "Match": "n/a"})
        else:
            best = best_plans(enumerate_plans(models, meta["total_laps"], estimate_pit_loss(laps))).iloc[0]
            stops_raced = top_raced.count("-")
            same_stops = best["Stops"] == stops_raced
            same_mix = _mix(best["Plan"]) == _mix(top_raced)
            row.update({
                "Model's best plan": f"{best['Stops']}-stop {best['Plan']} (stints {best['Stints']})",
                "Match": "yes" if same_stops and same_mix else ("stops only" if same_stops else "no"),
            })
        wear = {c: m.deg_s_per_lap for c, m in models.items() if m.usable}
        row["Wear s/lap (S/M/H)"] = " / ".join(
            f"{wear[c]:.3f}" if c in wear else "-" for c in ("SOFT", "MEDIUM", "HARD"))
        rows.append(row)
        print(row)
    return pd.DataFrame(rows)


def validate_prerace(year: int):
    """Predict every completed race of ``year`` from its practice sessions, as if before the race.

    Each prediction is calibrated only on races held before it (plus last season's
    races while fewer than five are available), and uses last year's pit stop cost.
    Two baselines: the season medians alone (no practice), and always "1-stop M-H".
    """
    import pandas as pd

    from .practice import calibration_before, load_practice, predict_models, race_setup, season_rows
    from .tracinginsights import load_session_ti

    this, last = season_rows(year), season_rows(year - 1)
    rows = []
    for event in this.sort_values("Round")["Event"].unique():
        rnd = int(this.loc[this["Event"] == event, "Round"].iloc[0])
        race = load_session_ti(year, event, "Race")
        raced = _raced(race)
        top_raced = raced.index[0]
        setup = race_setup(year, event)
        n = setup["total_laps"] or int(race["LapNumber"].max())
        cal = calibration_before(this, last, rnd)
        practice = load_practice(year, event)
        row = {"Round": rnd, "Race": event.replace(" Grand Prix", " GP"),
               "Most common plan raced": f"{top_raced} ({raced.iloc[0]} drivers)"}
        for label, weight in (("Season median", 0.0), ("50/50 blend", 0.5)):
            models, _, _ = predict_models(practice, cal, weight)
            if not can_plan(models):
                row[label] = "-"
                row[f"{label} match"] = "n/a"
                continue
            best = best_plans(enumerate_plans(models, n, setup["pit_loss_s"])).iloc[0]
            row[label] = f"{best['Stops']}-stop {best['Plan']} ({best['Stints']})"
            row[f"{label} match"] = _match(best["Stops"], best["Plan"], top_raced)
        row["Always M-H match"] = _match(1, "M-H", top_raced)
        rows.append(row)
        print(row)
    return pd.DataFrame(rows)


QUALI_METHODS = {  # name: (practice weight, similarity sharpness)
    "Practice only": (1.0, None),
    "Similar-sector history": (0.0, None),
    "All-sector history": (0.0, 0),
    "Blend: practice + similar sectors": (0.5, None),
    "Blend: practice + all sectors": (0.5, 0),
}


def validate_quali(year: int):
    """Predict each dry qualifying session of ``year`` from its practice and earlier rounds only."""
    import pandas as pd

    from .quali import (SHARPNESS, circuit_profile, history_gaps, is_wet, load_sector_session, practice_gaps,
                        predict, quali_order, score, season_history, weekend_push_sessions)
    from .tracinginsights import event_round, season_events

    history = season_history(year)
    rows = []
    for event in season_events(year):
        rnd = event_round(year, event)
        laps = load_sector_session(year, event, "Qualifying")
        if rnd is None or laps.empty or is_wet(laps):
            continue
        actual = quali_order(laps)
        drivers = laps.groupby("Driver")["Team"].first()
        prac, fastest = practice_gaps(weekend_push_sessions(year, event))
        profile = circuit_profile(year, event)
        hist_before = history[history["Round"] < rnd]
        for name, (w, sharp) in QUALI_METHODS.items():
            if hist_before.empty:
                hist = pd.DataFrame(np.nan, index=drivers.index, columns=["S1", "S2", "S3"])
            else:
                hist = history_gaps(hist_before, profile, rnd, drivers, SHARPNESS if sharp is None else sharp)
            pred = predict(prac, hist, fastest, w)
            rows.append({"Round": rnd, "Race": event.replace(" Grand Prix", " GP"), "Method": name,
                         "Predicted pole": pred.index[0], "Actual pole": actual[0],
                         **score(list(pred.index), actual)})
        print(event, rows[-1])
    return pd.DataFrame(rows)


def _match(stops: int, plan: str, raced: str) -> str:
    same_stops = stops == raced.count("-")
    if same_stops and _mix(plan) == _mix(raced):
        return "yes"
    return "stops only" if same_stops else "no"


def _score(col) -> str:
    return f"{(col == 'yes').sum()} exact, {col.isin(['yes', 'stops only']).sum()} right stops"


def main(argv=None):
    p = argparse.ArgumentParser(prog="f1strategy.validate")
    p.add_argument("--year", type=int, default=2025)
    p.add_argument("--gps", nargs="*", default=None)
    p.add_argument("--all", action="store_true", help="every race in the season (slow first run)")
    p.add_argument("--out", default="reports")
    p.add_argument("--pre-race", action="store_true", help="back-test predictions made from practice only")
    p.add_argument("--quali", action="store_true", help="back-test the qualifying estimator")
    a = p.parse_args(argv)
    if a.quali:
        table = validate_quali(a.year)
        path = Path(a.out) / f"quali-validation-{a.year}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        summary = (table.groupby("Method", sort=False)
                   .agg(Sessions=("Race", "size"), PoleRight=("PoleRight", "sum"),
                        MeanPosError=("MeanPosError", "mean"), RankCorr=("RankCorr", "mean"),
                        Top10Overlap=("Top10Overlap", "mean")).round(2).reset_index())
        default = table[table["Method"] == "Blend: practice + similar sectors"].drop(columns="Method")
        path.write_text(
            f"# Qualifying estimator vs reality, {a.year}\n\n"
            "Each dry qualifying session predicted from that weekend's practice (and sprint qualifying) "
            "and earlier rounds only.\n\n"
            "PoleRight: sessions where the predicted pole sitter took pole. MeanPosError: average places "
            "between predicted and actual position. RankCorr: rank correlation of the two orders (1 = identical). "
            "Top10Overlap: drivers correctly predicted to reach Q3, out of 10.\n\n"
            + md_table(summary) + "\n\n## Per session (practice + similar sectors)\n\n"
            + md_table(default.assign(MeanPosError=default["MeanPosError"].round(2),
                                      RankCorr=default["RankCorr"].round(2))) + "\n")
        print(summary.to_string())
        print(f"Written to {path}")
        return
    if a.pre_race:
        table = validate_prerace(a.year)
        path = Path(a.out) / f"prerace-validation-{a.year}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        wet = table["Most common plan raced"].str.contains(r"^[^ ]*[IW]")
        dry = table[~wet]
        path.write_text(
            f"# Pre-race predictions vs reality, {a.year}\n\n"
            f"Each race predicted before it was run, using only races held earlier (plus last season's while fewer than five are available) and, for the blend, its own practice sessions. "
            f"Out of {len(table)} races ({len(dry)} where the most common plan was all-dry):\n\n"
            f"- **Season medians (the default):** {_score(table['Season median match'])}\n"
            f"- 50/50 blend with practice long runs: {_score(table['50/50 blend match'])}\n"
            f"- Always 1-stop medium-hard: {_score(table['Always M-H match'])}\n\n"
            + md_table(table) + "\n")
        print(f"Written to {path}")
        return
    gps = sorted(set(ALIASES.values())) if a.all else (a.gps or DEFAULT_2025)
    table = validate(a.year, gps)
    path = Path(a.out) / f"validation-{a.year}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    matched = (table["Match"] == "yes").sum()
    modelled = (table["Match"] != "n/a").sum()
    path.write_text(
        f"# Model vs reality, {a.year}\n\n"
        f"The model's best plan matched the most common strategy raced in **{matched} of {modelled}** "
        f"modelled races.\n\n" + md_table(table) + "\n")
    print(f"Written to {path}")


if __name__ == "__main__":
    main()
