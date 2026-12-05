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
MAX_DEG_SE = 0.015  # trust a wear rate only if its standard error is below this (s/lap)
REFERENCE_ORDER = ("HARD", "MEDIUM", "SOFT")


@dataclass
class CompoundModel:
    compound: str
    deg_s_per_lap: float   # measured seconds lost per lap of tyre age
    offset_s: float        # raw pace vs the reference compound at tyre age 0 (negative = faster)
    n_laps: int
    n_stints: int
    usable: bool = True    # enough data to feed the optimiser
    deg_se: float = float("nan")  # standard error of the wear rate
    note: str = ""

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
    y = df["LapTimeS"].to_numpy()
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    return beta, names, y - X @ beta, X


def _uncertainty(X, resid, names):
    """Standard error per coefficient, and whether the data pins it down at all.

    A coefficient is identified only if it can be recovered from the rows of X
    (diagonal of pinv(X) @ X equals 1). Tyre wear is identified through pit stops:
    a car's pace change when its tyre age resets, relative to the rest of the field.
    """
    pinv = np.linalg.pinv(X)
    ident = np.isclose(np.einsum("ij,ji->i", pinv, X), 1.0, atol=1e-6)
    rank = np.linalg.matrix_rank(X)
    dof = max(len(resid) - rank, 1)
    sigma2 = float(resid @ resid) / dof
    se = np.sqrt(np.maximum(np.diag(pinv @ pinv.T) * sigma2, 0))
    return {n: (bool(i), float(e)) for n, i, e in zip(names, ident, se)}


def fit_degradation(clean: pd.DataFrame, total_laps: int | None = None,
                    min_stint_laps: int = 5) -> dict[str, CompoundModel]:
    """Fit wear rate and pace offset for every dry compound used.

    ``total_laps`` is accepted for backwards compatibility; lap effects make it unnecessary.
    """
    df = clean.copy()
    df["key"] = df["Driver"] + "#" + df["Stint"].astype(str)
    df = df[df.groupby("key")["LapTimeS"].transform("size") >= min_stint_laps]
    present = [c for c in REFERENCE_ORDER if c in set(df["Compound"])]
    stats = {c: (int((df["Compound"] == c).sum()), int(df.loc[df["Compound"] == c, "key"].nunique()))
             for c in present}
    compounds = [c for c in present if stats[c][0] >= MIN_LAPS and stats[c][1] >= MIN_STINTS]
    # Compounds without enough data are reported but never fitted: estimates from a
    # handful of laps are noise, and they can make the whole regression unstable.
    out = {c: CompoundModel(c, float("nan"), float("nan"), *stats[c], usable=False,
                            note=f"too little running (under {MIN_LAPS} laps / {MIN_STINTS} stints)")
           for c in present if c not in compounds}
    if len(compounds) < 2:
        for c in compounds:
            out[c] = CompoundModel(c, float("nan"), float("nan"), *stats[c], usable=False,
                                   note="only dry compound with enough running")
        return out

    for _ in range(3):  # refit without compounds that turn out not to be measurable
        fit_df = df[df["Compound"].isin(compounds)]
        counts = fit_df["Compound"].value_counts()
        ref = max(compounds, key=lambda c: (counts[c], c == "HARD"))
        beta, names, resid, X = _solve(fit_df, compounds, ref)
        mad = np.median(np.abs(resid - np.median(resid))) * 1.4826
        keep = np.abs(resid) <= 3.5 * mad if mad > 0 else np.ones(len(fit_df), bool)
        fit_df = fit_df[keep]
        beta, names, resid, X = _solve(fit_df, compounds, ref)
        coef = dict(zip(names, beta))
        unc = _uncertainty(X, resid, names)

        bad = []
        for c in compounds:
            ident_deg, se = unc[("deg", c)]
            ident_off = True if c == ref else unc[("offset", c)][0]
            if not (ident_deg and ident_off) or se > MAX_DEG_SE:
                bad.append(c)
        if not bad or len(compounds) - len(bad) < 2:
            break
        for c in bad:
            out[c] = CompoundModel(c, float("nan"), float("nan"), *stats[c], usable=False,
                                   note="wear not measurable (too few pit stops in the data)")
        compounds = [c for c in compounds if c not in bad]

    for c in compounds:
        d = fit_df[fit_df["Compound"] == c]
        ident_deg, se = unc[("deg", c)]
        ident_off = True if c == ref else unc[("offset", c)][0]
        ok = ident_deg and ident_off and se <= MAX_DEG_SE
        out[c] = CompoundModel(
            compound=c,
            deg_s_per_lap=round(float(coef[("deg", c)]), 4) if ok else float("nan"),
            offset_s=round(0.0 if c == ref else float(coef[("offset", c)]), 3) if ok else float("nan"),
            n_laps=int(len(d)),
            n_stints=int(d["key"].nunique()),
            usable=ok,
            deg_se=round(se, 4) if ok else float("nan"),
            note="" if ok else "wear not measurable (too few pit stops in the data)",
        )
    if sum(m.usable for m in out.values()) < 2:
        for c, m in out.items():
            if m.usable:
                out[c] = CompoundModel(c, float("nan"), float("nan"), m.n_laps, m.n_stints, usable=False,
                                       note="only dry compound that could be measured")
    return out


def can_plan(models: dict[str, CompoundModel]) -> bool:
    return sum(m.usable for m in models.values()) >= 2


def models_table(models: dict[str, CompoundModel]) -> pd.DataFrame:
    order = {"SOFT": 0, "MEDIUM": 1, "HARD": 2}
    rows = sorted(models.values(), key=lambda m: order.get(m.compound, 9))
    return pd.DataFrame([{
        "compound": m.compound, "deg_s_per_lap": m.deg_s_per_lap, "deg_se": m.deg_se,
        "offset_s": m.offset_s, "n_laps": m.n_laps, "n_stints": m.n_stints,
        "usable": "yes" if m.usable else f"no: {m.note}",
    } for m in rows])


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
