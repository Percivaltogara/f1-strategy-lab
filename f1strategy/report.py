"""End-to-end race report: data -> models -> charts -> markdown summary."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd

from . import plots
from .data import estimate_pit_loss, pit_stops, representative_laps
from .degradation import MIN_LAPS, MIN_STINTS, can_plan, fit_degradation, models_table
from .simulate import best_plans, enumerate_plans, sensitivity
from .undercut import evaluate_undercuts, undercut_summary


def md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for row in df.itertuples(index=False):
        lines.append("| " + " | ".join(str(v) for v in row) + " |")
    return "\n".join(lines)


def slug(meta: dict) -> str:
    return re.sub(r"[^a-z0-9]+", "-", f"{meta['year']} {meta['event']}".lower()).strip("-")


def _raced(laps: pd.DataFrame) -> pd.Series:
    return (laps.groupby(["Driver", "Stint"])["Compound"].first().groupby("Driver")
            .agg(lambda s: "-".join(c[0] for c in s)).value_counts())


def build_report(laps: pd.DataFrame, meta: dict, out_root: str | Path = "reports") -> Path:
    out = Path(out_root) / slug(meta)
    out.mkdir(parents=True, exist_ok=True)
    n = meta["total_laps"]

    clean = representative_laps(laps)
    models = fit_degradation(clean)
    plannable = can_plan(models)
    pit_loss = estimate_pit_loss(laps)
    if pit_loss != pit_loss:  # NaN: no green-flag stops to measure
        pit_loss = 22.0
    uc = evaluate_undercuts(laps)
    ucs = undercut_summary(uc)
    stops = pit_stops(laps)
    raced = _raced(laps)
    wet_share = float(laps["Compound"].isin(["INTERMEDIATE", "WET"]).mean())

    plots.strategy_chart(laps, meta, out / "strategy.png")
    has_uc = plots.undercut_chart(uc, meta, out / "undercuts.png") is not None
    findings = []

    if plannable:
        plans = enumerate_plans(models, n, pit_loss)
        top = best_plans(plans)
        sens = sensitivity(models, n, pit_loss)
        plots.degradation_chart(clean, models, meta, out / "degradation.png")
        plots.pit_window_chart(plans, meta, out / "pit_window.png")
        best = top.iloc[0]
        findings.append(
            f"**Model's optimal plan:** {best['Stops']}-stop on {best['Mix'].replace('+', ' + ')}, "
            f"stints of {best['Stints']} laps (pit on lap {', '.join(map(str, best['PitLaps']))}). "
            f"Most common plan actually raced: {raced.index[0]} ({raced.iloc[0]} drivers).")
    else:
        why = (f"{wet_share:.0%} of laps were run on wet-weather tyres"
               if wet_share > 0.3 else "safety cars and short stints left too few clean laps")
        findings.append(
            f"**No strategy model for this race:** {why}, so fewer than two dry compounds had enough "
            f"clean running (at least {MIN_LAPS} laps over {MIN_STINTS} stints) to measure tyre wear. "
            f"Most common plan actually raced: {raced.index[0]} ({raced.iloc[0]} drivers).")

    findings.append(f"**Pit stop cost:** about {pit_loss:.1f} s under green flag, from {len(stops)} stops.")

    if plannable:
        best_one = plans[(plans["Stops"] == best["Stops"]) & (plans["Mix"] == best["Mix"])]
        if best["Stops"] == 1:
            laps_ok = sorted(p[0] for p in best_one.loc[best_one["DeltaS"] <= 2.0, "PitLaps"])
            if laps_ok:
                findings.append(f"**Pit window:** pitting anywhere from lap {laps_ok[0]} to {laps_ok[-1]} costs "
                                "under 2 s against the optimum, so teams had freedom to time the stop around traffic.")
        usable = [m for m in models.values() if m.usable]
        worst = max(usable, key=lambda m: m.deg_s_per_lap)
        if worst.deg_s_per_lap <= 0.02:
            findings.append("**Tyre wear:** too small to measure on any compound (all under 0.02 s per lap). "
                            "This was a low-wear race, so pit timing cost little and track position mattered more.")
        else:
            findings.append(f"**Fastest-wearing compound:** {worst.compound.title()} at "
                            f"{worst.deg_s_per_lap:.3f} s per lap of tyre age.")
        thin = [m.compound.title() for m in models.values() if not m.usable]
        if thin:
            findings.append(f"**Not modelled:** {', '.join(thin)} had too little running "
                            "to estimate reliably, so the optimiser does not use it.")
    if ucs.get("attempts"):
        k = ucs["attempts"]
        findings.append(f"**Undercut:** {k} green-flag attempt{'s' if k != 1 else ''}, "
                        f"{ucs['success_rate']:.0%} succeeded, median gain {ucs['median_gain_s']:+.2f} s.")
    if plannable:
        key = sens["BestStops"].astype(str) + sens["BestMix"]
        flip = sens[key != key[sens["DegScale"] == 1.0].iloc[0]]
        if not flip.empty:
            f = flip.iloc[0]
            findings.append(f"**Sensitivity:** at {f['DegScale']:.0%} of the measured wear the best plan becomes a "
                            f"{f['BestStops']}-stop on {f['BestMix']}, so the call depends on the tyre estimate.")
        else:
            findings.append("**Sensitivity:** the optimal plan holds from 60% to 150% of measured wear, "
                            "so the call is robust.")

    md = [
        f"# {plots.title(meta)}: strategy report",
        f"_Source: {meta['source']}. {n} laps, {len(clean)} representative dry laps._",
        "", "## Key findings", "", *[f"- {f}" for f in findings], "",
        "## Strategies raced", "", "![Strategies](strategy.png)", "",
    ]
    if plannable:
        md += [
            "## Tyre degradation", "", "![Degradation](degradation.png)", "",
            md_table(models_table(models)), "",
            "_deg_s_per_lap: seconds lost per lap of tyre age, comparing cars on the same lap. "
            "offset_s: raw pace vs the reference compound on fresh tyres (negative = faster). "
            "Negative wear rates mean wear was too small to detect; the optimiser treats them as 0._", "",
            "## Pit window", "", "![Pit window](pit_window.png)", "",
            md_table(top.assign(DeltaS=top["DeltaS"].round(2))), "",
            "### What if the tyres wear faster or slower?", "", md_table(sens), "",
        ]
    else:
        md += ["## Dry running per compound", "", md_table(models_table(models)[["compound", "n_laps", "n_stints", "usable"]]), ""]
    if has_uc:
        md += ["## Undercut battles", "", "![Undercuts](undercuts.png)", "", md_table(uc), ""]
    (out / "README.md").write_text("\n".join(md))
    (out / "summary.json").write_text(json.dumps({
        "meta": meta, "pit_loss_s": round(pit_loss, 2), "modelled": plannable,
        "wet_share": round(wet_share, 3),
        "models": models_table(models).to_dict(orient="records"),
        "best_plans": top.astype({"PitLaps": str}).to_dict(orient="records") if plannable else [],
        "undercut": ucs,
    }, indent=2, default=str))
    return out
