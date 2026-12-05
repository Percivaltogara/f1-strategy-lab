"""Back-test: does the model's best plan match what teams actually ran?

    python -m f1strategy.validate --year 2025 --gps Monza Bahrain Hungary
    python -m f1strategy.validate --year 2025 --all

Writes ``reports/validation-<year>.md``. A plan "matches" when the model's
number of stops and compound mix equal those of the most common strategy raced.
"""

from __future__ import annotations

import argparse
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


def main(argv=None):
    p = argparse.ArgumentParser(prog="f1strategy.validate")
    p.add_argument("--year", type=int, default=2025)
    p.add_argument("--gps", nargs="*", default=None)
    p.add_argument("--all", action="store_true", help="every race in the season (slow first run)")
    p.add_argument("--out", default="reports")
    a = p.parse_args(argv)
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
