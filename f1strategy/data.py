"""Loading and cleaning race lap data.

Everything downstream works on a plain pandas DataFrame with these columns:

    Driver, Team, LapNumber, LapTimeS, RaceTimeS, Stint, Compound, TyreLife,
    Position, IsPitInLap, IsPitOutLap, TrackStatus

``load_race`` builds that frame from FastF1. ``synthetic.make_race`` builds the
same frame offline, which is what the tests and the demo use.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

COLUMNS = [
    "Driver", "Team", "LapNumber", "LapTimeS", "RaceTimeS", "Stint", "Compound",
    "TyreLife", "Position", "IsPitInLap", "IsPitOutLap", "TrackStatus",
]

DRY_COMPOUNDS = ["SOFT", "MEDIUM", "HARD"]


def load_race(year: int, gp: str | int, cache_dir: str | Path = ".fastf1-cache") -> tuple[pd.DataFrame, dict]:
    """Load a race from FastF1 and return (laps, meta)."""
    import fastf1  # imported lazily so tests run without network access

    Path(cache_dir).mkdir(parents=True, exist_ok=True)
    fastf1.Cache.enable_cache(str(cache_dir))
    session = fastf1.get_session(year, gp, "R")
    session.load(telemetry=False, weather=False, messages=False)

    meta = {
        "year": year,
        "event": session.event["EventName"],
        "total_laps": int(session.laps["LapNumber"].max()),
        "source": "FastF1",
    }
    return normalize_fastf1_laps(session.laps), meta


def normalize_fastf1_laps(raw: pd.DataFrame) -> pd.DataFrame:
    """Convert a FastF1 ``Laps`` object into the project's standard frame."""
    df = pd.DataFrame({
        "Driver": raw["Driver"].astype(str),
        "Team": raw["Team"].astype(str),
        "LapNumber": raw["LapNumber"].astype(int),
        "LapTimeS": raw["LapTime"].dt.total_seconds(),
        # FastF1 'Time' is session time at the end of the lap: comparable across drivers.
        "RaceTimeS": raw["Time"].dt.total_seconds(),
        "Stint": raw["Stint"],
        "Compound": raw["Compound"].astype(str).str.upper(),
        "TyreLife": raw["TyreLife"],
        "Position": raw["Position"],
        "IsPitInLap": raw["PitInTime"].notna(),
        "IsPitOutLap": raw["PitOutTime"].notna(),
        "TrackStatus": raw["TrackStatus"].astype(str),
    })
    return df[COLUMNS].sort_values(["Driver", "LapNumber"]).reset_index(drop=True)


def representative_laps(laps: pd.DataFrame, slow_cutoff: float = 1.07) -> pd.DataFrame:
    """Keep green-flag racing laps that reflect true pace.

    Drops lap 1, in- and out-laps, any lap run under yellow / SC / VSC / red
    (TrackStatus other than "1"), laps with missing data, and laps slower than
    ``slow_cutoff`` x the driver's median (traffic, mistakes, damage).
    """
    df = laps.dropna(subset=["LapTimeS", "TyreLife", "Compound", "Stint"])
    df = df[
        (df["LapNumber"] > 1)
        & ~df["IsPitInLap"]
        & ~df["IsPitOutLap"]
        & (df["TrackStatus"] == "1")
        & df["Compound"].isin(DRY_COMPOUNDS)
    ]
    median = df.groupby("Driver")["LapTimeS"].transform("median")
    return df[df["LapTimeS"] <= median * slow_cutoff].copy()


def pit_stops(laps: pd.DataFrame) -> pd.DataFrame:
    """One row per pit stop: driver, in-lap, compounds before and after."""
    rows = []
    for driver, d in laps.sort_values("LapNumber").groupby("Driver"):
        d = d.reset_index(drop=True)
        for i in range(1, len(d)):
            if d.loc[i, "Stint"] != d.loc[i - 1, "Stint"]:
                rows.append({
                    "Driver": driver,
                    "InLap": int(d.loc[i - 1, "LapNumber"]),
                    "From": d.loc[i - 1, "Compound"],
                    "To": d.loc[i, "Compound"],
                })
    return pd.DataFrame(rows, columns=["Driver", "InLap", "From", "To"])


def estimate_pit_loss(laps: pd.DataFrame) -> float:
    """Median time lost to a stop: (in-lap + out-lap) minus two typical laps.

    "Typical" is the driver's own median over the three green-flag laps before the
    stop, so the estimate stays fair when conditions change (e.g. a drying track).
    """
    losses = []
    for _, stop in pit_stops(laps).iterrows():
        d = laps[laps["Driver"] == stop["Driver"]].set_index("LapNumber")
        lap_in, lap_out = stop["InLap"], stop["InLap"] + 1
        if lap_in not in d.index or lap_out not in d.index:
            continue
        if not (d.loc[lap_in, "TrackStatus"] == "1" and d.loc[lap_out, "TrackStatus"] == "1"):
            continue  # stops under SC/VSC are cheap and would bias the estimate
        before = d.loc[max(2, lap_in - 3):lap_in - 1]
        before = before[(before["TrackStatus"] == "1") & ~before["IsPitInLap"] & ~before["IsPitOutLap"]]
        if len(before) < 2:
            continue
        typical = before["LapTimeS"].median()
        loss = d.loc[lap_in, "LapTimeS"] + d.loc[lap_out, "LapTimeS"] - 2 * typical
        if np.isfinite(loss) and 5 < loss < 60:
            losses.append(loss)
    return float(np.median(losses)) if losses else float("nan")
