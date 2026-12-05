"""Undercut / overcut evaluator.

An *undercut attempt* is recorded when driver A pits while running within
``max_gap`` seconds behind driver B, and B pits within the next ``window`` laps.
The outcome is read off the timing gap once both cars have completed their
out-laps:

* ``gap_before``  A's deficit to B at the end of the lap before A pitted
* ``gap_after``   A's deficit to B at the end of B's out-lap
* ``gained_s``    gap_before - gap_after (positive = A gained time)

If A finishes that comparison ahead (gap_after < 0) the undercut worked;
otherwise B's overcut held. Battles with a safety car or VSC anywhere in the
window are flagged, because a neutralised stop is a different decision.
"""

from __future__ import annotations

import pandas as pd

from .data import pit_stops


def evaluate_undercuts(laps: pd.DataFrame, max_gap: float = 3.5, window: int = 5) -> pd.DataFrame:
    rt = laps.pivot_table(index="LapNumber", columns="Driver", values="RaceTimeS")
    status = laps.pivot_table(index="LapNumber", columns="Driver", values="TrackStatus", aggfunc="first")
    stops = pit_stops(laps)
    first_stop = {}  # driver -> list of in-laps
    for _, s in stops.iterrows():
        first_stop.setdefault(s["Driver"], []).append(int(s["InLap"]))

    rows = []
    for _, s in stops.iterrows():
        a, la = s["Driver"], int(s["InLap"])
        before = la - 1
        if before < 1 or before not in rt.index or pd.isna(rt.at[before, a]):
            continue
        gaps = rt.loc[before] - rt.at[before, a]  # negative = that driver is ahead of A
        ahead = gaps[(gaps < 0) & (gaps >= -max_gap)]
        if ahead.empty:
            continue
        b = ahead.idxmax()  # the car directly in front
        b_stops = [lb for lb in first_stop.get(b, []) if la < lb <= la + window]
        if not b_stops:
            continue
        lb = b_stops[0]
        after = lb + 1
        if after not in rt.index or pd.isna(rt.at[after, a]) or pd.isna(rt.at[after, b]):
            continue

        gap_before = float(-gaps[b])
        gap_after = float(rt.at[after, a] - rt.at[after, b])
        span = status.loc[before:after, [a, b]].astype(str)
        neutralised = bool((span != "1").any().any())

        rows.append({
            "Attacker": a,
            "Defender": b,
            "AttackerPitLap": la,
            "DefenderPitLap": lb,
            "LapsDelay": lb - la,
            "GapBefore": round(gap_before, 3),
            "GapAfter": round(gap_after, 3),
            "GainedS": round(gap_before - gap_after, 3),
            "Result": "Undercut worked" if gap_after < 0 else "Overcut held",
            "Neutralised": neutralised,
        })
    return pd.DataFrame(rows, columns=[
        "Attacker", "Defender", "AttackerPitLap", "DefenderPitLap", "LapsDelay",
        "GapBefore", "GapAfter", "GainedS", "Result", "Neutralised",
    ])


def undercut_summary(table: pd.DataFrame) -> dict:
    green = table[~table["Neutralised"]]
    if green.empty:
        return {"attempts": 0}
    return {
        "attempts": int(len(green)),
        "success_rate": round(float((green["Result"] == "Undercut worked").mean()), 3),
        "median_gain_s": round(float(green["GainedS"].median()), 3),
        "median_gain_by_delay": green.groupby("LapsDelay")["GainedS"].median().round(3).to_dict(),
    }
