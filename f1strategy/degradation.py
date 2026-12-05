"""Tyre degradation model.

Each representative lap time is explained as

    lap_time = driver_pace + lap_effect + compound_offset + deg_rate[compound] * tyre_age

* ``driver_pace``      one number per driver: car and driver speed
* ``lap_effect``       one number per lap, shared by every car on track: fuel burn,
                       track rubbering in, wind, temperature. Comparing cars on the
                       *same lap* removes all of these without having to guess a fuel effect.
* ``compound_offset``  raw pace of a fresh tyre relative to the reference compound
* ``deg_rate``         seconds lost per lap of tyre age, per compound

Fitted by ordinary least squares with one round of outlier removal (laps more
than 3.5 robust standard deviations from the fit are dropped and the model refit).

Two safeguards keep the optimiser honest on real data:

* A compound with too little data (``MIN_LAPS`` laps or ``MIN_STINTS`` stints)
  is reported but flagged ``usable=False`` and left out of the optimiser.
* A negative wear rate is physically implausible (it means wear was too small
  to detect); it is reported as measured but used as 0 by the optimiser.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

MIN_LAPS = 60
MIN_STINTS = 4
REFERENCE_ORDER = ("HARD", "MEDIUM", "SOFT")


@dataclass
class CompoundModel:
    compound: str
    deg_s_per_lap: float   # measured seconds lost per lap of tyre age
    offset_s: float        # raw pace vs the reference compound at tyre age 0 (negative = faster)
    n_laps: int
    n_stints: int
    usable: bool = True    # enough data to feed the optimiser

    @property
    def deg_for_planning(self) -> float:
        return max(self.deg_s_per_lap, 0.0)


def _design(df: pd.DataFrame, compounds: list[str], ref: str):
    cols, names = [], []
    for d in sorted(df["Driver"].unique()):
        cols.append((df["Driver"] == d).astype(float).to_numpy()); names.append(("driver", d))
    laps = sorted(df["LapNumber"].unique())
    for lap in laps[1:]:
        cols.append((df["LapNumber"] == lap).astype(float).to_numpy()); names.append(("lap", lap))
    for c in compounds:
        if c != ref:
            cols.append((df["Compound"] == c).astype(float).to_numpy()); names.append(("offset", c))
        cols.append(((df["Compound"] == c) * df["TyreLife"]).astype(float).to_numpy()); names.append(("deg", c))
    return np.column_stack(cols), names


def _solve(df, compounds, ref):
    X, names = _design(df, compounds, ref)
    beta, *_ = np.linalg.lstsq(X, df["LapTimeS"].to_numpy(), rcond=None)
    return beta, names, df["LapTimeS"].to_numpy() - X @ beta


def fit_degradation(clean: pd.DataFrame, total_laps: int | None = None,
                    min_stint_laps: int = 5) -> dict[str, CompoundModel]:
    """Fit wear rate and pace offset for every dry compound used.

    ``total_laps`` is accepted for backwards compatibility; lap effects make it unnecessary.
    """
    df = clean.copy()
    df["key"] = df["Driver"] + "#" + df["Stint"].astype(str)
    df = df[df.groupby("key")["LapTimeS"].transform("size") >= min_stint_laps]
    compounds = [c for c in REFERENCE_ORDER if c in set(df["Compound"])]
    if not compounds:
        return {}
    # Reference = the compound with the most laps, preferring HARD on ties.
    counts = df["Compound"].value_counts()
    ref = max(compounds, key=lambda c: (counts[c], c == "HARD"))

    beta, names, resid = _solve(df, compounds, ref)
    mad = np.median(np.abs(resid - np.median(resid))) * 1.4826
    keep = np.abs(resid) <= 3.5 * mad if mad > 0 else np.ones(len(df), bool)
    df = df[keep]
    beta, names, _ = _solve(df, compounds, ref)
    coef = dict(zip(names, beta))

    out = {}
    for c in compounds:
        d = df[df["Compound"] == c]
        n_laps, n_stints = len(d), d["key"].nunique()
        out[c] = CompoundModel(
            compound=c,
            deg_s_per_lap=round(float(coef[("deg", c)]), 4),
            offset_s=round(0.0 if c == ref else float(coef[("offset", c)]), 3),
            n_laps=int(n_laps),
            n_stints=int(n_stints),
            usable=bool(n_laps >= MIN_LAPS and n_stints >= MIN_STINTS),
        )
    return out


def models_table(models: dict[str, CompoundModel]) -> pd.DataFrame:
    order = {"SOFT": 0, "MEDIUM": 1, "HARD": 2}
    rows = sorted(models.values(), key=lambda m: order.get(m.compound, 9))
    return pd.DataFrame([{**m.__dict__, "usable": "yes" if m.usable else "no (too little data)"} for m in rows])


def tyre_effect(clean: pd.DataFrame, models: dict[str, CompoundModel]) -> pd.DataFrame:
    """Each lap's time minus its driver's and lap's shared effects, for plotting wear.

    Computed as: lap time - same-lap median of all cars - driver's median residual.
    A simple, model-free view of the same idea, so the chart does not just redraw the fit.
    """
    df = clean[clean["Compound"].isin(models)].copy()
    df["Rel"] = df["LapTimeS"] - df.groupby("LapNumber")["LapTimeS"].transform("median")
    df["Rel"] -= df.groupby("Driver")["Rel"].transform("median")
    df["Rel"] -= df.groupby(["Driver", "Stint"])["Rel"].transform(lambda s: s.iloc[:3].median())
    return df
