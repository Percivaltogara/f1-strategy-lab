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


def build_prerace_report(practice: pd.DataFrame, meta: dict, cal, pit_loss: float,
                         out_root: str | Path = "reports", weight: float | None = None) -> Path:
    """Strategy prediction made before the race, from practice long runs.

    ``meta`` needs year, event, total_laps and source (plus pit_loss_source for the text);
    ``cal`` is a ``practice.Calibration``.
    """
    import numpy as np

    from .practice import PRACTICE_WEIGHT, predict_models

    out = Path(out_root) / (slug(meta) + "-prerace")
    out.mkdir(parents=True, exist_ok=True)
    n = meta["total_laps"]
    weight = PRACTICE_WEIGHT if weight is None else weight
    models, table, runs = predict_models(practice, cal, weight)
    findings = []
    md = [f"# {plots.title(meta)}: pre-race strategy prediction",
          f"_Source: {meta['source']}, practice sessions only. Calibrated on {len(cal.races)} earlier races._", ""]

    if not can_plan(models):
        findings.append("**No prediction:** fewer than two dry compounds have season data to model.")
        md += ["## Key findings", "", *[f"- {f}" for f in findings], ""]
        (out / "README.md").write_text("\n".join(md))
        return out

    plans = enumerate_plans(models, n, pit_loss)
    top = best_plans(plans)
    sens = sensitivity(models, n, pit_loss)
    best = top.iloc[0]
    plots.prerace_wear_chart(table, meta, out / "wear.png", weight)
    plots.pit_window_chart(plans, meta, out / "pit_window.png")

    findings.append(
        f"**Predicted best plan:** {best['Stops']}-stop on {best['Mix'].replace('+', ' + ')}, "
        f"stints of {best['Stints']} laps (pit on lap {', '.join(map(str, best['PitLaps']))}).")
    runner = top.iloc[1] if len(top) > 1 else None
    if runner is not None:
        findings.append(f"**Next best:** {runner['Stops']}-stop {runner['Plan']}, {runner['DeltaS']:.1f} s slower.")
    same = plans[(plans["Stops"] == best["Stops"]) & (plans["Mix"] == best["Mix"])]
    if best["Stops"] == 1:
        ok = sorted(p[0] for p in same.loc[same["DeltaS"] <= 2.0, "PitLaps"])
        findings.append(f"**Pit window:** any lap from {ok[0]} to {ok[-1]} costs under 2 s against the best lap.")
    key = sens["BestStops"].astype(str) + sens["BestMix"]
    flip = sens[key != key[sens["DegScale"] == 1.0].iloc[0]]
    if flip.empty:
        findings.append("**Robustness:** the call holds from 60% to 150% of the predicted wear.")
    else:
        f = flip.iloc[0]
        findings.append(f"**Robustness:** at {f['DegScale']:.0%} of the predicted wear the best plan becomes a "
                        f"{f['BestStops']}-stop on {f['BestMix']}.")
    if weight == 0:
        findings.append(f"**Wear source:** season medians from {len(cal.races)} earlier races. In the back-test "
                        "these beat a blend with practice, so practice is shown only as a cross-check.")
        checks = [f"{r.compound.title()} {r.practice_wear:.3f} vs {r.season_wear:.3f}"
                  for r in table.itertuples() if np.isfinite(r.practice_wear)]
        if checks:
            findings.append("**Practice cross-check** (calibrated practice wear vs season median, s/lap): "
                            + "; ".join(checks) + ".")
    for r in table[table["source"].str.contains(r"\(")].itertuples():
        why = r.source.split("(")[-1].rstrip(")")
        findings.append(f"**{r.compound.title()} not measured in practice** ({why}).")
    findings.append(f"**Pit stop cost:** {pit_loss:.1f} s ({meta.get('pit_loss_source', 'measured')}).")

    long = (runs.groupby(["Session", "Compound"])["Run"].nunique().unstack(fill_value=0)
            .reindex(columns=[c for c in ("SOFT", "MEDIUM", "HARD") if c in set(runs["Compound"])]))
    md += [
        "## Key findings", "", *[f"- {f}" for f in findings], "",
        "## Predicted tyre wear", "", "![Predicted wear](wear.png)", "",
        md_table(table.astype(object).where(table.notna(), "-")), "",
        f"_practice_wear: the slope of lap time against tyre age in long runs, plus a calibration of "
        f"{cal.shift:+.3f} s/lap (the median gap between race wear and practice slope over earlier races). "
        f"predicted_wear: {weight:.0%} practice, {1 - weight:.0%} season median. "
        "pace_vs_hard_s: season median pace on fresh tyres vs the hard (negative = faster)._", "",
        "### Long runs found (race simulations of 6+ laps)", "", md_table(long.reset_index()), "",
        "## Pit window", "", "![Pit window](pit_window.png)", "",
        md_table(top.assign(DeltaS=top["DeltaS"].round(2))), "",
        "### What if the tyres wear faster or slower?", "", md_table(sens), "",
        "## What this does not know", "",
        "- Grid positions, safety cars and team tactics (covering a rival's stop).",
        "- Pace gaps between compounds are season medians, not measured at this track.",
        "- Compound names map to different Pirelli compounds at each track, so season medians mix them.", "",
    ]
    (out / "README.md").write_text("\n".join(md))
    (out / "summary.json").write_text(json.dumps({
        "meta": meta, "pit_loss_s": round(pit_loss, 2), "practice_weight": weight,
        "calibration": {"shift_s_per_lap": round(cal.shift, 4), "races": cal.races},
        "models": table.to_dict(orient="records"),
        "best_plans": top.astype({"PitLaps": str}).to_dict(orient="records"),
    }, indent=2, default=str))
    return out


def build_quali_report(pred: pd.DataFrame, prac: pd.DataFrame, hist: pd.DataFrame, profile, similar,
                       meta: dict, out_root: str | Path = "reports") -> Path:
    """Predicted qualifying order with sector-by-sector detail."""
    out = Path(out_root) / (slug(meta) + "-quali")
    out.mkdir(parents=True, exist_ok=True)
    plots.quali_chart(pred, meta, out / "quali.png")
    sectors = ["S1", "S2", "S3"]

    def rank(df):
        lap = df[sectors].sum(axis=1)
        return lap.rank(method="min").astype("Int64")

    table = pred.assign(**{k: pred[k].round(2) for k in sectors}, GapS=pred["GapS"].round(3),
                        PracticeRank=rank(prac.reindex(pred.index)) if len(prac) else pd.NA,
                        HistoryRank=rank(hist.reindex(pred.index)))
    table = table.reset_index()[["Pos", "Driver", "Team", "GapS", *sectors, "PracticeRank", "HistoryRank"]]
    table.columns = ["Pos", "Driver", "Team", "Gap (s)", "S1 gap %", "S2 gap %", "S3 gap %",
                     "Practice rank", "History rank"]
    fastest = []
    for k in sectors:
        top = pred[k].sort_values().head(3)
        fastest.append({"Sector": k, "Fastest": ", ".join(f"{d} ({v:+.2f}%)" for d, v in top.items())})
    top3 = ", ".join(f"{d} ({t})" for d, t in zip(pred.index[:3], pred["Team"][:3]))
    md = [
        f"# {plots.title(meta)}: predicted qualifying",
        f"_Source: {meta['source']}. Practice push laps (soft tyres) blended 50/50 with each driver's "
        f"qualifying pace this season in sectors of similar layout. This predicts the qualifying result, "
        f"not the grid: penalties are applied later._", "",
        "## Key findings", "",
        f"- **Predicted pole:** {pred.index[0]} ({pred['Team'].iloc[0]}), "
        f"{pred['GapS'].iloc[1]:.3f} s clear of {pred.index[1]}.",
        f"- **Predicted top three:** {top3}.",
        *[f"- **{f['Sector']} fastest:** {f['Fastest']}" for f in fastest], "",
        "![Predicted qualifying](quali.png)", "",
        "## Predicted order", "", md_table(table.astype(object).where(table.notna(), "-")), "",
        "_Gaps are to the fastest predicted car in each sector. Practice rank and History rank show where "
        "each source alone would put the driver._", "",
    ]
    if profile is not None:
        prof = profile.assign(**{c: (profile[c] * 100).round(0).astype(int) for c in
                                 ["Straight", "Low", "Medium", "High"]}).reset_index()
        prof.columns = ["Sector", "Length (m)", "Straight %", "Low-speed %", "Medium-speed %", "High-speed %"]
        md += ["## What each sector is like, and where else it appears", "",
               md_table(prof), "", md_table(similar), "",
               "_Similarity compares the share of straight, low-, medium- and high-speed track "
               "(100% = identical mix)._", ""]
    else:
        md += ["_This circuit has no section data, so history uses every sector equally._", ""]
    (out / "README.md").write_text("\n".join(md))
    (out / "prediction.json").write_text(pred.reset_index().to_json(orient="records", indent=2))
    # Everything the app needs to re-weight practice vs history without downloading again.
    (out / "quali_summary.json").write_text(json.dumps({
        "meta": meta,
        "teams": pred["Team"].to_dict(),
        "practice_gaps": prac[sectors].astype(float).where(prac[sectors].notna(), None).to_dict(orient="index")
        if len(prac) else {},
        "history_gaps": hist[sectors].astype(float).to_dict(orient="index"),
        "fastest_s": {k: float(v) for k, v in pred.attrs.get("fastest", {}).items()},
        "profile": profile.reset_index().to_dict(orient="records") if profile is not None else None,
        "similar": similar.to_dict(orient="records") if similar is not None else None,
    }, indent=2, default=str))
    return out
