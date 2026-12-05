"""Tyre degradation model.

Lap time on a given compound is modelled as

    fuel_corrected_time = stint_base + deg_rate[compound] * tyre_age

1. **Fuel correction.** A car gets faster as it burns fuel. Each lap of fuel
   still on board costs roughly ``FUEL_S_PER_LAP`` seconds, so we subtract
   ``FUEL_S_PER_LAP * laps_remaining`` to put every lap on an equal footing.
2. **Within-stint demeaning.** Subtracting each stint's own mean removes
   driver and car pace, so the slope estimate is not polluted by "Verstappen is
   fast" and only measures how quickly *the tyre* falls away.
3. **Compound offset.** For drivers who ran two compounds, the gap between
   their stint baselines (at tyre age 0) gives the raw pace of one compound
   relative to another. The median across drivers is reported.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

FUEL_S_PER_LAP = 0.03  # typical public estimate: ~0.03 s per lap of fuel on board


@dataclass
class CompoundModel:
    compound: str
    deg_s_per_lap: float   # seconds lost per lap of tyre age
    offset_s: float        # raw pace vs the reference compound at tyre age 0 (negative = faster)
    n_laps: int
    n_stints: int
    r2: float


def fuel_correct(laps: pd.DataFrame, total_laps: int, fuel_s_per_lap: float = FUEL_S_PER_LAP) -> pd.Series:
    return laps["LapTimeS"] - fuel_s_per_lap * (total_laps - laps["LapNumber"])


def fit_degradation(clean: pd.DataFrame, total_laps: int, min_stint_laps: int = 5) -> dict[str, CompoundModel]:
    """Fit a degradation rate and pace offset for every dry compound used."""
    df = clean.copy()
    df["T"] = fuel_correct(df, total_laps)
    df["key"] = df["Driver"] + "#" + df["Stint"].astype(str)
    sizes = df.groupby("key")["T"].transform("size")
    df = df[sizes >= min_stint_laps]

    slopes: dict[str, float] = {}
    stats: dict[str, tuple[int, int, float]] = {}
    for comp, d in df.groupby("Compound"):
        x = d["TyreLife"] - d.groupby("key")["TyreLife"].transform("mean")
        y = d["T"] - d.groupby("key")["T"].transform("mean")
        denom = float((x ** 2).sum())
        if denom == 0:
            continue
        b = float((x * y).sum() / denom)
        resid = y - b * x
        ss_tot = float((y ** 2).sum())
        r2 = 1 - float((resid ** 2).sum()) / ss_tot if ss_tot > 0 else 0.0
        slopes[comp] = b
        stats[comp] = (len(d), d["key"].nunique(), r2)

    # Baseline of each stint at tyre age 0, using the fitted compound slope.
    df = df[df["Compound"].isin(slopes)]
    df["base"] = df["T"] - df["Compound"].map(slopes) * df["TyreLife"]
    bases = df.groupby(["Driver", "Compound"])["base"].mean().unstack()

    ref = "HARD" if "HARD" in slopes else max(stats, key=lambda c: stats[c][0])
    offsets = {}
    for comp in slopes:
        if comp == ref:
            offsets[comp] = 0.0
            continue
        diff = (bases[comp] - bases[ref]).dropna() if comp in bases and ref in bases else pd.Series(dtype=float)
        offsets[comp] = float(diff.median()) if len(diff) else float("nan")

    return {
        c: CompoundModel(c, round(slopes[c], 4), round(offsets[c], 3), *stats[c][:2], round(stats[c][2], 3))
        for c in slopes
    }


def models_table(models: dict[str, CompoundModel]) -> pd.DataFrame:
    order = {"SOFT": 0, "MEDIUM": 1, "HARD": 2}
    rows = sorted(models.values(), key=lambda m: order.get(m.compound, 9))
    return pd.DataFrame([m.__dict__ for m in rows])
