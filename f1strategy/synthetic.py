"""Synthetic race generator.

Produces a lap table in the same format as ``data.normalize_fastf1_laps`` with
*known* tyre parameters, so the models can be tested against ground truth and
the project runs without internet access (``python -m f1strategy --demo``).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .data import COLUMNS

TRUE_DEG = {"SOFT": 0.090, "MEDIUM": 0.055, "HARD": 0.030}     # s per lap of tyre age
TRUE_OFFSET = {"SOFT": -0.60, "MEDIUM": -0.30, "HARD": 0.0}     # s vs HARD at age 0
FUEL = 0.03
IN_LAP_LOSS, OUT_LAP_LOSS = 4.0, 18.0
DRIVERS = ["VER", "NOR", "PIA", "LEC", "HAM", "RUS", "ANT", "SAI", "ALB", "ALO",
           "STR", "GAS", "OCO", "BEA", "HUL", "BOR", "TSU", "LAW", "HAD", "COL"]


def make_race(total_laps: int = 53, seed: int = 7, base_lap: float = 82.0,
              safety_car_lap: int | None = None) -> tuple[pd.DataFrame, dict]:
    rng = np.random.default_rng(seed)
    plans = [
        [("MEDIUM", None), ("HARD", None)],
        [("MEDIUM", None), ("HARD", None)],
        [("HARD", None), ("MEDIUM", None)],
        [("SOFT", None), ("HARD", None)],
        [("MEDIUM", None), ("HARD", None), ("SOFT", None)],
    ]
    rows = []
    for i, drv in enumerate(DRIVERS):
        pace = base_lap + i * 0.08 + rng.normal(0, 0.05)
        plan = plans[rng.integers(len(plans))]
        if len(plan) == 2:
            stops = [int(rng.integers(16, 31))]
        else:
            stops = sorted([int(rng.integers(13, 22)), int(rng.integers(32, 42))])
        stint, tyre_life, race_t = 1, 0, i * 0.6  # grid gaps
        comp = plan[0][0]
        for lap in range(1, total_laps + 1):
            tyre_life += 1
            sc = safety_car_lap is not None and safety_car_lap <= lap < safety_car_lap + 4
            t = (pace + FUEL * (total_laps - lap) + TRUE_OFFSET[comp]
                 + TRUE_DEG[comp] * tyre_life + rng.normal(0, 0.18))
            if lap == 1:
                t += 5.0
            if sc:
                t = base_lap * 1.35 + rng.normal(0, 0.3)
            pit_in = lap in stops
            pit_out = lap - 1 in stops
            if pit_in:
                t += IN_LAP_LOSS * (0.5 if sc else 1)
            if pit_out:
                t += OUT_LAP_LOSS * (0.5 if sc else 1)
            if rng.random() < 0.02 and not (pit_in or pit_out):
                t += rng.uniform(1.5, 4)  # traffic / lock-up
            race_t += t
            rows.append({
                "Driver": drv, "Team": f"Team {i // 2 + 1}", "LapNumber": lap,
                "LapTimeS": t, "RaceTimeS": race_t, "Stint": stint, "Compound": comp,
                "TyreLife": tyre_life, "Position": np.nan, "IsPitInLap": pit_in,
                "IsPitOutLap": pit_out, "TrackStatus": "4" if sc else "1",
            })
            if pit_in:
                stint += 1
                tyre_life = 0
                comp = plan[stint - 1][0]
    df = pd.DataFrame(rows)[COLUMNS]
    df["Position"] = df.groupby("LapNumber")["RaceTimeS"].rank(method="first").astype(int)
    meta = {"year": "", "event": "Demo Grand Prix (synthetic data)", "total_laps": total_laps, "source": "synthetic"}
    return df.sort_values(["Driver", "LapNumber"]).reset_index(drop=True), meta


PRACTICE_FUEL = 0.08  # s/lap a long run gets faster from fuel burn and track evolution


def make_practice(seed: int = 5, base_lap: float = 82.0, hard_runs: int = 6) -> pd.DataFrame:
    """Synthetic practice sessions (FP1 and FP2) in the standard frame plus a ``Session`` column.

    Each driver does short runs (out-lap, push lap, cool-down lap) and one long
    run per session. Long-run laps follow ``TRUE_OFFSET + TRUE_DEG x tyre age``
    and get ``PRACTICE_FUEL`` faster per lap, so a long-run slope is
    ``TRUE_DEG - PRACTICE_FUEL``. Only ``hard_runs`` long runs are on the hard.
    """
    rng = np.random.default_rng(seed)
    rows, long_run = [], 0
    for session in ("Practice 1", "Practice 2"):
        for i, drv in enumerate(DRIVERS):
            pace = base_lap + i * 0.08 + rng.normal(0, 0.05)
            lap, stint, t_ses = 0, 0, 0.0
            fuel = rng.uniform(0.8, 2.0)  # unknown fuel load: a constant per run

            def add(t, comp, life, pin=False, pout=False):
                nonlocal lap, t_ses
                lap += 1
                t_ses += t
                rows.append({"Driver": drv, "Team": f"Team {i // 2 + 1}", "LapNumber": lap, "LapTimeS": t,
                             "RaceTimeS": t_ses, "Stint": stint, "Compound": comp, "TyreLife": life,
                             "Position": np.nan, "IsPitInLap": pin, "IsPitOutLap": pout,
                             "TrackStatus": "1", "Session": session})

            for _ in range(2):  # short runs on softs: out-lap, push lap, cool-down, in-lap
                stint += 1
                add(base_lap * 1.3, "SOFT", 1, pout=True)
                add(pace - 2.5 + rng.normal(0, 0.1), "SOFT", 2)
                add(base_lap * 1.45, "SOFT", 3)
                add(base_lap * 1.3, "SOFT", 4, pin=True)
            comp = "HARD" if long_run < hard_runs else ("MEDIUM" if i % 2 else "SOFT")
            long_run += 1
            stint += 1
            age0 = int(rng.integers(1, 4))
            add(base_lap * 1.3, comp, age0, pout=True)
            for j in range(int(rng.integers(8, 13))):
                age = age0 + 1 + j
                t = (pace + fuel + TRUE_OFFSET[comp] + TRUE_DEG[comp] * age - PRACTICE_FUEL * j
                     + rng.normal(0, 0.15))
                add(t, comp, age)
            add(base_lap * 1.3, comp, age + 1, pin=True)
    return pd.DataFrame(rows)[COLUMNS + ["Session"]]
