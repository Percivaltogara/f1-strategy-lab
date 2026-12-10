"""Pre-race strategy prediction from practice long runs.

Before the race there are no race laps to fit, so the race model cannot be
used. This module looks at two sources, much as a revenue manager weighs
this week's booking pickup against the historical booking curve:

1. **This weekend's practice long runs.** Teams rehearse the race on Friday
   with runs of many laps on one set of tyres. A long run is at least
   ``MIN_RUN_LAPS`` consecutive green-flag laps in one stint, each within
   ``RUN_BAND`` of the stint's median (this drops single push laps and the slow
   cool-down laps that follow them). Fitting lap time against tyre age, with
   one baseline per run, gives a slope per compound.

   That slope is not race wear. Fuel burns off and the track rubbers in during
   a run, teams use different engine and battery modes, and practice is a
   different time of day. So the slope is **calibrated** against races that
   have already happened this season: ``shift`` is the median gap between race
   wear and the practice slope from the same weekend.

2. **The season so far.** The median race wear and pace gap of each compound
   across the season's completed races.

   predicted wear = w x (practice slope + shift) + (1 - w) x season median wear

**The default is w = 0: the season medians.** In the 2026 back-test
(``python -m f1strategy.validate --year 2026 --pre-race``), predicting each race
from earlier races only, a 50/50 blend called 5 of 22 strategies exactly and the
season medians alone called 8. Practice is still fitted and reported as a
cross-check; pass ``weight`` to blend it in. With a blend, a compound with too
few long runs, or a calibrated practice wear below zero, uses the season median
alone. Pace gaps
between compounds always use the season medians: practice fuel loads are
unknown, so practice cannot measure them fairly.

Pit stop cost and race distance come from last year's race at the same
circuit. The resulting ``CompoundModel``s feed the existing optimiser
(``simulate.enumerate_plans``) unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .data import DRY_COMPOUNDS, estimate_pit_loss, representative_laps
from .degradation import CompoundModel, fit_degradation

SESSIONS = ("Practice 1", "Practice 2", "Practice 3")
COMPOUNDS = ("SOFT", "MEDIUM", "HARD")
MIN_RUN_LAPS = 6           # laps in a run to count as a race simulation
RUN_BAND = 0.025           # a run lap must be within 2.5% of its stint's median
MIN_PRACTICE_LAPS = 20     # long-run laps a compound needs before practice is used
MIN_PRACTICE_RUNS = 3      # long runs a compound needs before practice is used
PRACTICE_WEIGHT = 0.0      # weight on practice vs the season median (0 = season only, see above)
MIN_CALIBRATION_RACES = 5  # completed races needed; otherwise last season's are added
DEFAULT_PIT_LOSS = 22.0


# ---------------------------------------------------------------- long runs

def long_runs(laps: pd.DataFrame) -> pd.DataFrame:
    """Return the laps that belong to long runs, with a ``Run`` id and ``RunLap`` (0, 1, ...).

    ``laps`` is a standard lap frame; a ``Session`` column, if present, keeps runs
    from different sessions apart.
    """
    df = laps.copy()
    if "Session" not in df:
        df["Session"] = ""
    df = df.dropna(subset=["LapTimeS", "TyreLife", "Stint"])
    # Concatenating an empty session (no FP2/FP3 on sprint weekends) leaves object dtypes.
    df = df.astype({"LapTimeS": float, "TyreLife": float, "Stint": float, "LapNumber": int,
                    "IsPitInLap": bool, "IsPitOutLap": bool, "TrackStatus": str})
    df = df[df["Compound"].isin(DRY_COMPOUNDS) & ~df["IsPitInLap"] & ~df["IsPitOutLap"]
            & (df["TrackStatus"] == "1")]
    keys = ["Session", "Driver", "Stint"]
    med = df.groupby(keys)["LapTimeS"].transform("median")
    df = df[(df["LapTimeS"] - med).abs() <= RUN_BAND * med].sort_values(keys + ["LapNumber"])

    # A new run starts whenever kept laps are not consecutive in the session
    # (one dropped lap, e.g. a lift for traffic, is allowed inside a run).
    gap = df.groupby(keys)["LapNumber"].diff()
    df["Run"] = (gap.isna() | (gap > 2)).cumsum()
    size = df.groupby("Run")["LapTimeS"].transform("size")
    df = df[size >= MIN_RUN_LAPS].copy()
    df["Run"] = df.groupby("Run").ngroup()
    df["RunLap"] = df.groupby("Run").cumcount()
    return df.reset_index(drop=True)


@dataclass
class PracticeSlope:
    compound: str
    slope_s_per_lap: float  # lap time change per lap of tyre age inside a long run
    se: float               # its standard error
    n_laps: int
    n_runs: int

    @property
    def enough(self) -> bool:
        return (self.n_laps >= MIN_PRACTICE_LAPS and self.n_runs >= MIN_PRACTICE_RUNS
                and np.isfinite(self.slope_s_per_lap))


def practice_slopes(laps: pd.DataFrame) -> tuple[dict[str, PracticeSlope], pd.DataFrame]:
    """Fit lap time = run baseline + slope[compound] x tyre age over all long runs.

    One round of outlier removal (laps more than 3.5 robust SDs from the fit).
    Returns (slopes by compound, long-run laps used).
    """
    runs = long_runs(laps)
    comps = [c for c in COMPOUNDS if c in set(runs["Compound"])]
    if not comps:
        return {}, runs
    slope, se, fitted = _run_slopes(runs, comps)
    resid = runs["LapTimeS"].to_numpy() - fitted
    mad = np.median(np.abs(resid - np.median(resid))) * 1.4826
    if mad > 0:
        runs = runs[np.abs(resid) <= 3.5 * mad].reset_index(drop=True)
        slope, se, _ = _run_slopes(runs, comps)
    out = {}
    for c in comps:
        d = runs[runs["Compound"] == c]
        out[c] = PracticeSlope(c, slope.get(c, float("nan")), se.get(c, float("nan")),
                               int(len(d)), int(d["Run"].nunique()))
    return out, runs


def _run_slopes(runs: pd.DataFrame, comps: list[str]):
    """OLS with one dummy per run and one tyre-age slope per compound."""
    run_ids = sorted(runs["Run"].unique())
    cols = [(runs["Run"] == r).astype(float).to_numpy() for r in run_ids]
    cols += [((runs["Compound"] == c) * runs["TyreLife"]).astype(float).to_numpy() for c in comps]
    X = np.column_stack(cols)
    y = runs["LapTimeS"].to_numpy(float)
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    dof = max(len(y) - np.linalg.matrix_rank(X), 1)
    cov = np.linalg.pinv(X.T @ X) * float(resid @ resid) / dof
    k = len(run_ids)
    slope, se = {}, {}
    for i, c in enumerate(comps):
        if (runs["Compound"] == c).sum() >= 2:
            slope[c] = float(beta[k + i])
            se[c] = float(np.sqrt(max(cov[k + i, k + i], 0)))
    return slope, se, X @ beta


# ---------------------------------------------------------------- calibration

def weekend_rows(practice: pd.DataFrame, race: pd.DataFrame, label: str) -> list[dict]:
    """One row per dry compound comparing a weekend's practice slope with its race model."""
    slopes, _ = practice_slopes(practice)
    race_models = fit_degradation(representative_laps(race))
    hard = race_models.get("HARD")
    rows = []
    for c in COMPOUNDS:
        p, r = slopes.get(c), race_models.get(c)
        rows.append({
            "Race": label, "Compound": c,
            "PracticeSlope": p.slope_s_per_lap if p is not None and p.enough else np.nan,
            "RaceWear": r.deg_s_per_lap if r is not None and r.usable else np.nan,
            "RaceOffsetVsHard": (r.offset_s - hard.offset_s
                                 if r is not None and r.usable and hard is not None and hard.usable else np.nan),
        })
    return rows


@dataclass
class Calibration:
    shift: float                 # median (race wear - practice slope), s/lap
    season_wear: dict            # compound -> median race wear, s/lap
    season_offset: dict          # compound -> median pace vs HARD on fresh tyres, s
    races: list = field(default_factory=list)

    @classmethod
    def from_rows(cls, rows: pd.DataFrame) -> "Calibration":
        gap = (rows["RaceWear"] - rows["PracticeSlope"]).dropna()
        wear = rows.dropna(subset=["RaceWear"]).groupby("Compound")["RaceWear"].median()
        off = rows.dropna(subset=["RaceOffsetVsHard"]).groupby("Compound")["RaceOffsetVsHard"].median()
        return cls(
            shift=float(gap.median()) if len(gap) else 0.0,
            season_wear={c: float(wear[c]) for c in wear.index},
            season_offset={**{c: float(off[c]) for c in off.index}, "HARD": 0.0},
            races=sorted(rows.dropna(subset=["RaceWear"])["Race"].unique()),
        )


def predict_models(practice: pd.DataFrame, cal: Calibration, weight: float = PRACTICE_WEIGHT
                   ) -> tuple[dict[str, CompoundModel], pd.DataFrame, pd.DataFrame]:
    """Predicted tyre model per compound. Returns (models, explanation table, long-run laps).

    ``weight`` is the share given to practice (0 = season medians only, used as a baseline).
    """
    slopes, runs = practice_slopes(practice)
    models, rows = {}, []
    for c in COMPOUNDS:
        p = slopes.get(c)
        season = cal.season_wear.get(c, float("nan"))
        prac = p.slope_s_per_lap + cal.shift if p is not None and p.enough else float("nan")
        implausible = np.isfinite(prac) and prac < 0
        if implausible:
            # Tyres cannot get faster with age: the runs were dominated by track evolution
            # (e.g. a dusty street circuit), so practice says nothing about wear here.
            prac = float("nan")
        no_practice = "practice wear below zero" if implausible else "too few long runs"
        if not np.isfinite(season):
            wear, source = float("nan"), "no data"
        elif weight > 0 and np.isfinite(prac):
            wear, source = weight * prac + (1 - weight) * season, "practice + season"
        elif weight > 0:
            wear, source = season, f"season only ({no_practice})"
        else:
            wear = season
            source = "season median" if np.isfinite(prac) else f"season median ({no_practice})"
        usable = np.isfinite(wear) and c in cal.season_offset
        models[c] = CompoundModel(
            compound=c, deg_s_per_lap=round(wear, 4) if usable else float("nan"),
            offset_s=round(cal.season_offset.get(c, float("nan")), 3),
            n_laps=p.n_laps if p else 0, n_stints=p.n_runs if p else 0, usable=bool(usable),
            note="" if usable else "no season data for this compound",
        )
        rows.append({
            "compound": c, "long_runs": p.n_runs if p else 0, "long_run_laps": p.n_laps if p else 0,
            "practice_wear": round(prac, 3),
            "practice_se": round(p.se, 3) if np.isfinite(prac) else float("nan"),
            "season_wear": round(season, 3),
            "predicted_wear": round(wear, 3) if usable else float("nan"),
            "pace_vs_hard_s": round(cal.season_offset.get(c, float("nan")), 2), "source": source,
        })
    return models, pd.DataFrame(rows), runs


# ---------------------------------------------------------------- real data (network)

def load_practice(year: int, gp: str) -> pd.DataFrame:
    """All published practice sessions of a weekend, with a ``Session`` column."""
    from .tracinginsights import load_session_ti

    frames = []
    for s in SESSIONS:
        d = load_session_ti(year, gp, s)
        if len(d):
            frames.append(d.assign(Session=s))
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def season_rows(year: int) -> pd.DataFrame:
    """Calibration rows for every completed race of ``year``, with its round number."""
    from .tracinginsights import event_round, load_session_ti, season_events

    rows = []
    for event in season_events(year):
        race = load_session_ti(year, event, "Race")
        practice = load_practice(year, event) if len(race) else pd.DataFrame()
        if race.empty or practice.empty:
            continue
        rnd = event_round(year, event)
        rows += [{**r, "Year": year, "Round": rnd, "Event": event}
                 for r in weekend_rows(practice, race, f"{year} {event}")]
    return pd.DataFrame(rows, columns=["Race", "Compound", "PracticeSlope", "RaceWear",
                                       "RaceOffsetVsHard", "Year", "Round", "Event"])


def calibration_before(this_year: pd.DataFrame, last_year: pd.DataFrame | None,
                       before_round: int | None, exclude: str | None = None) -> Calibration:
    """Calibrate on races before ``before_round``; add last season's if there are too few."""
    rows = this_year
    if before_round is not None:
        rows = rows[rows["Round"].notna() & (rows["Round"] < before_round)]
    if exclude is not None:
        rows = rows[rows["Event"] != exclude]
    if rows.dropna(subset=["RaceWear"])["Race"].nunique() < MIN_CALIBRATION_RACES and last_year is not None:
        rows = pd.concat([rows, last_year], ignore_index=True)
    return Calibration.from_rows(rows)


def calibrate(year: int, before_round: int | None = None, exclude: str | None = None) -> Calibration:
    """Calibrate on this season's completed races; add last season's if there are too few."""
    rows = season_rows(year)
    kept = rows if before_round is None else rows[rows["Round"].notna() & (rows["Round"] < before_round)]
    if exclude is not None:
        kept = kept[kept["Event"] != exclude]
    enough = kept.dropna(subset=["RaceWear"])["Race"].nunique() >= MIN_CALIBRATION_RACES
    return calibration_before(rows, None if enough else season_rows(year - 1), before_round, exclude)


def last_year_race(year: int, gp: str) -> tuple[pd.DataFrame, str | None]:
    """Last year's race at the same circuit (matched by circuit, so renamed events still match)."""
    from .tracinginsights import event_name, load_session_ti, season_events, session_info

    def circuit(info):
        return (info or {}).get("session_info", {}).get("Meeting", {}).get("Circuit", {}).get("Key")

    event = event_name(gp, year)
    key = circuit(session_info(year, event, "Practice 1") or session_info(year, event, "Race"))
    # Without a circuit id we can only trust an event of the same name.
    candidates = [event] if key is None else [event] + [e for e in season_events(year - 1) if e != event]
    for e in candidates:
        last = session_info(year - 1, e, "Race")
        if last and (key is None or circuit(last) == key):
            return load_session_ti(year - 1, e, "Race"), e
    return pd.DataFrame(), None


def race_setup(year: int, gp: str, total_laps: int | None = None) -> dict:
    """Race distance and pit stop cost for a pre-race prediction."""
    from .tracinginsights import event_name, session_info

    event = event_name(gp, year)
    prev, prev_event = last_year_race(year, gp)
    pit = estimate_pit_loss(prev) if len(prev) else float("nan")
    if total_laps is None:
        this = session_info(year, event, "Race")
        total_laps = (this or {}).get("total_laps")  # scheduled distance, published with the race
    if total_laps is None and len(prev):
        total_laps = int(prev["LapNumber"].max())
    return {
        "total_laps": int(total_laps) if total_laps else None,
        "pit_loss_s": round(pit, 2) if np.isfinite(pit) else DEFAULT_PIT_LOSS,
        "pit_loss_source": f"{year - 1} {prev_event}" if np.isfinite(pit) else "default (no race here last year)",
    }
