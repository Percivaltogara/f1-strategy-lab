"""Race strategy optimiser.

Using the fitted degradation model and the measured pit-lane loss, this
enumerates every legal one-stop and two-stop plan (at least two different dry
compounds, minimum stint length) and returns the fastest.

Only *relative* race time matters, so the driver's base pace and the fuel
effect, which are the same for every plan, are left out. A stint of ``n``
laps on compound ``c`` costs

    n * offset_c + deg_c * n * (n + 1) / 2

This is the same trade-off a revenue manager faces when choosing when to move
a rate: pay a known cost now (the pit stop / the discount) to stop a cost that
grows every day you wait (tyre wear / lost demand).
"""

from __future__ import annotations

import itertools
import math

import pandas as pd

from .degradation import CompoundModel


def _stint_cost(m: CompoundModel, n: int, deg_scale: float = 1.0) -> float:
    offset = 0.0 if math.isnan(m.offset_s) else m.offset_s
    return n * offset + m.deg_for_planning * deg_scale * n * (n + 1) / 2


def enumerate_plans(models: dict[str, CompoundModel], total_laps: int, pit_loss: float,
                    min_stint: int = 8, deg_scale: float = 1.0) -> pd.DataFrame:
    comps = [c for c in ("SOFT", "MEDIUM", "HARD") if c in models and models[c].usable]
    if len(comps) < 2:
        raise ValueError("Need at least two compounds with enough data to plan a legal strategy.")
    rows = []
    for c1, c2 in itertools.product(comps, repeat=2):
        if c1 == c2:
            continue
        for p in range(min_stint, total_laps - min_stint + 1):
            t = _stint_cost(models[c1], p, deg_scale) + _stint_cost(models[c2], total_laps - p, deg_scale) + pit_loss
            rows.append({"Stops": 1, "Plan": f"{c1[0]}-{c2[0]}", "PitLaps": (p,), "TimeS": t})
    for c1, c2, c3 in itertools.product(comps, repeat=3):
        if len({c1, c2, c3}) < 2:
            continue
        for p1 in range(min_stint, total_laps - 2 * min_stint + 1):
            for p2 in range(p1 + min_stint, total_laps - min_stint + 1):
                t = (_stint_cost(models[c1], p1, deg_scale)
                     + _stint_cost(models[c2], p2 - p1, deg_scale)
                     + _stint_cost(models[c3], total_laps - p2, deg_scale)
                     + 2 * pit_loss)
                rows.append({"Stops": 2, "Plan": f"{c1[0]}-{c2[0]}-{c3[0]}", "PitLaps": (p1, p2), "TimeS": t})
    df = pd.DataFrame(rows)
    # In a linear wear model the order of stints doesn't change the total (M-H == H-M),
    # so plans are grouped by compound mix and number of stops.
    order = {"S": 0, "M": 1, "H": 2}
    df["Mix"] = df["Plan"].map(lambda p: "+".join(sorted(set(p.split("-")), key=order.get)))
    df["Stints"] = [
        _stint_lengths(p, total_laps) for p in df["PitLaps"]
    ]
    df["TimeS"] = df["TimeS"].round(6)
    df["DeltaS"] = df["TimeS"] - df["TimeS"].min()
    # Tie-break mirror plans consistently: softer compound first.
    df["_first"] = df["Plan"].str[0].map(order)
    return df.sort_values(["TimeS", "_first"]).drop(columns="_first").reset_index(drop=True)


def _stint_lengths(pit_laps: tuple, total_laps: int) -> str:
    edges = (0, *pit_laps, total_laps)
    return "/".join(str(b - a) for a, b in zip(edges, edges[1:]))


def best_plans(plans: pd.DataFrame, n: int = 5) -> pd.DataFrame:
    """Best plan for each (stops, compound mix), top ``n`` overall."""
    best = plans.loc[plans.groupby(["Stops", "Mix"])["TimeS"].idxmin()].sort_values("TimeS")
    return best.head(n)[["Stops", "Mix", "Plan", "PitLaps", "Stints", "DeltaS"]].reset_index(drop=True)


def sensitivity(models: dict[str, CompoundModel], total_laps: int, pit_loss: float,
                scales=(0.6, 0.8, 1.0, 1.2, 1.5), min_stint: int = 8) -> pd.DataFrame:
    """How the optimal plan changes if tyres wear faster or slower than measured."""
    rows = []
    for s in scales:
        plans = enumerate_plans(models, total_laps, pit_loss, min_stint, deg_scale=s)
        top = plans.iloc[0]
        one = plans[plans["Stops"] == 1].iloc[0]
        two = plans[plans["Stops"] == 2].iloc[0]
        rows.append({
            "DegScale": s,
            "BestStops": int(top["Stops"]),
            "BestMix": top["Mix"],
            "Stints": top["Stints"],
            "TwoStopMinusOneStopS": round(two["TimeS"] - one["TimeS"], 2),
        })
    return pd.DataFrame(rows)
