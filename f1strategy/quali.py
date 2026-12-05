"""Qualifying result estimator: practice push laps plus pace in similar sectors.

A lap is three timed sectors. For each sector this module predicts every
driver's gap to the fastest car, in percent, from two sources:

1. **Practice push laps.** Each driver's best valid sector times on the soft
   tyre in each practice session (and sprint qualifying, on sprint weekends),
   as a gap to that session's fastest. A driver's best showing across the
   sessions counts.

2. **History in similar sectors.** Every sector of every circuit gets a
   *layout profile*: the share of its distance that is straight, low-speed,
   medium-speed and high-speed track. The split comes from TracingInsights'
   curated circuit sections; the sector boundaries come from one fast lap's
   telemetry. Two sectors are similar when their profiles match:

       similarity = 1 - (sum of |share differences|) / 2      (1 = identical, 0 = nothing shared)

   A driver's history for a sector is their average qualifying gap in earlier
   sectors this season, weighted by ``similarity ** SHARPNESS`` and by recency
   (``HALF_LIFE`` races). Gaps above ``GAP_CAP`` percent are capped: a gap that
   large is a crash, traffic or a mistake, not pace.

   predicted gap = w x practice gap + (1 - w) x history gap

The predicted lap is the sum of the three predicted sectors, converted to
seconds with the fastest practice sector times. The order of predicted laps is
the predicted qualifying result (not the grid: penalties are applied later).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

SECTION_TYPES = ("Straight", "Low", "Medium", "High")
SECTORS = ("S1", "S2", "S3")
SHARPNESS = 4        # higher = only very similar sectors count
HALF_LIFE = 6        # races: a sector this many races ago counts half as much
GAP_CAP = 3.0        # percent; larger gaps are incidents, not pace
MIN_HISTORY_WEIGHT = 0.5  # below this a driver's own history is too thin; the team's is used
QUALI_WEIGHT = 0.5   # default weight on practice vs history (see README for the back-test)
PUSH_SESSIONS = ("Practice 1", "Practice 2", "Practice 3")
SEGMENTS = {"Q3": 3, "Q2": 2, "Q1": 1, "SQ3": 3, "SQ2": 2, "SQ1": 1}


# ---------------------------------------------------------------- laps with sectors

def normalize_sector_laps(d: dict) -> pd.DataFrame:
    """A TracingInsights lap file as a frame with sector times and qualifying segment."""
    def col(k):
        return [None if v in (None, "None", "") else v for v in d.get(k, [None] * len(d["lap"]))]

    df = pd.DataFrame({
        "Driver": col("drv"), "Team": col("team"),
        "LapNumber": pd.to_numeric(pd.Series(col("lap")), errors="coerce"),
        "LapTimeS": pd.to_numeric(pd.Series(col("time")), errors="coerce"),
        "S1": pd.to_numeric(pd.Series(col("s1")), errors="coerce"),
        "S2": pd.to_numeric(pd.Series(col("s2")), errors="coerce"),
        "S3": pd.to_numeric(pd.Series(col("s3")), errors="coerce"),
        "Compound": pd.Series(col("compound")).astype(str).str.upper(),
        "Deleted": pd.Series(col("del")).fillna(False).astype(bool),
        "InOut": pd.Series(col("pin")).notna() | pd.Series(col("pout")).notna(),
        "TrackStatus": pd.Series(col("status")).astype(str),
        "Segment": pd.Series(col("qs")),
    })
    return df


def valid_push_laps(laps: pd.DataFrame, compound: str | None = None) -> pd.DataFrame:
    df = laps[~laps["Deleted"] & ~laps["InOut"] & (laps["TrackStatus"] == "1")]
    if compound is not None:
        df = df[df["Compound"] == compound]
    return df


def best_sectors(laps: pd.DataFrame, compound: str | None = None) -> pd.DataFrame:
    """Each driver's best valid time in each sector (one row per driver)."""
    df = valid_push_laps(laps, compound)
    out = df.groupby("Driver").agg(Team=("Team", "first"), S1=("S1", "min"), S2=("S2", "min"), S3=("S3", "min"))
    for s in SECTORS:  # a sector far faster than the field's typical best is a timing glitch
        out.loc[out[s] < 0.98 * out[s].median(), s] = np.nan
    return out


def sector_gaps(best: pd.DataFrame) -> pd.DataFrame:
    """Percent gap to the fastest driver in each sector."""
    g = best[list(SECTORS)].apply(lambda s: (s / s.min() - 1) * 100)
    return g.assign(Team=best["Team"])


def is_wet(laps: pd.DataFrame) -> bool:
    return bool(laps["Compound"].isin(["INTERMEDIATE", "WET"]).mean() > 0.3)


def quali_order(laps: pd.DataFrame) -> list[str]:
    """Actual classification: furthest segment reached, then best valid lap in that segment."""
    df = laps[~laps["Deleted"] & laps["LapTimeS"].notna() & laps["Segment"].isin(SEGMENTS)].copy()
    df["Seg"] = df["Segment"].map(SEGMENTS)
    reached = df.groupby("Driver")["Seg"].max()
    df = df[df["Seg"] == df["Driver"].map(reached)]
    best = df.groupby("Driver")["LapTimeS"].min()
    order = pd.DataFrame({"Seg": reached, "Best": best}).sort_values(["Seg", "Best"], ascending=[False, True])
    return list(order.index)


# ---------------------------------------------------------------- sector layout profiles

def sector_profile(tel_time, tel_distance, s1: float, s2: float, bands: list[tuple]) -> pd.DataFrame:
    """Share of each sector's distance that is Straight / Low / Medium / High speed.

    ``bands`` are (type, start %, end %) of the lap. Sector ends are where the
    telemetry clock reaches ``s1`` and ``s1 + s2``.
    """
    t, d = np.asarray(tel_time, float), np.asarray(tel_distance, float)
    total = d[-1]
    edges = [0.0, float(np.interp(s1, t, d)), float(np.interp(s1 + s2, t, d)), total]
    rows = []
    for k in range(3):
        lo, hi = edges[k], edges[k + 1]
        share = dict.fromkeys(SECTION_TYPES, 0.0)
        for typ, a, b in bands:
            a_m, b_m = a / 100 * total, b / 100 * total
            share[typ] += max(0.0, min(hi, b_m) - max(lo, a_m))
        length = hi - lo
        rows.append({"Sector": SECTORS[k], "LengthM": round(length),
                     **{typ: share[typ] / length for typ in SECTION_TYPES}})
    return pd.DataFrame(rows).set_index("Sector")


def similarity(p: pd.Series, q: pd.Series) -> float:
    return float(1 - 0.5 * np.abs(p[list(SECTION_TYPES)].to_numpy() - q[list(SECTION_TYPES)].to_numpy()).sum())


# ---------------------------------------------------------------- prediction

def practice_gaps(sessions: list[pd.DataFrame]) -> tuple[pd.DataFrame, pd.Series]:
    """Best showing per driver across push sessions (soft tyres), and the fastest sector times."""
    gaps, fastest = [], []
    for laps in sessions:
        best = best_sectors(laps, "SOFT")
        if best.empty:
            continue
        gaps.append(sector_gaps(best))
        fastest.append(best[list(SECTORS)].min())
    if not gaps:
        return pd.DataFrame(columns=list(SECTORS) + ["Team"]), pd.Series(dtype=float)
    allg = pd.concat(gaps)
    teams = allg.groupby(level=0)["Team"].last()
    return allg[list(SECTORS)].groupby(level=0).min().assign(Team=teams), pd.concat(fastest, axis=1).min(axis=1)


def history_gaps(history: pd.DataFrame, target_profile: pd.DataFrame | None, target_round: int,
                 drivers: pd.Series, sharpness: float = SHARPNESS) -> pd.DataFrame:
    """Similarity- and recency-weighted history gap per driver and target sector.

    ``history`` rows: Driver, Team, Round, Sector, Gap, and the four section shares
    (NaN where the circuit has no section data). ``drivers`` maps driver -> team.
    With no target profile (or ``sharpness=0``), every past sector counts equally.
    """
    h = history.copy()
    h["Gap"] = h["Gap"].clip(upper=GAP_CAP)
    h["Recency"] = 0.5 ** ((target_round - h["Round"]) / HALF_LIFE)
    out = pd.DataFrame(index=drivers.index, columns=list(SECTORS), dtype=float)
    for k in SECTORS:
        if target_profile is not None and sharpness > 0:
            prof = target_profile.loc[k]
            known = h[list(SECTION_TYPES)].notna().all(axis=1)
            sim = pd.Series(0.0, index=h.index)
            sim[known] = h.loc[known, list(SECTION_TYPES)].apply(lambda r: similarity(prof, r), axis=1)
            w = sim.clip(lower=0) ** sharpness * h["Recency"]
        else:
            w = h["Recency"]
        hw = h.assign(W=w)
        hw = hw[hw["W"] > 0]
        by_driver = _weighted(hw, "Driver")
        by_team = _weighted(hw, "Team")
        field = float(np.average(hw["Gap"], weights=hw["W"])) if len(hw) else np.nan
        for drv, team in drivers.items():
            g, wsum = by_driver.get(drv, (np.nan, 0.0))
            if wsum < MIN_HISTORY_WEIGHT:  # new or returning driver: use the team's history
                g = by_team.get(team, (field, 0.0))[0]
            out.loc[drv, k] = g
    return out


def _weighted(hw: pd.DataFrame, key: str) -> dict:
    res = {}
    for name, d in hw.groupby(key):
        res[name] = (float(np.average(d["Gap"], weights=d["W"])), float(d["W"].sum()))
    return res


def predict(prac: pd.DataFrame, hist: pd.DataFrame, fastest: pd.Series, weight: float = QUALI_WEIGHT
            ) -> pd.DataFrame:
    """Combine practice and history gaps into a predicted order.

    Returns one row per driver: predicted gap per sector (%), predicted lap gap (s), position.
    """
    rows = []
    for drv in hist.index:
        r = {"Driver": drv}
        lap_s = 0.0
        for k in SECTORS:
            p = prac[k].get(drv, np.nan) if k in prac else np.nan
            h = hist.loc[drv, k]
            if np.isfinite(p) and np.isfinite(h):
                g = weight * p + (1 - weight) * h
            elif np.isfinite(h):
                g = h
            else:
                g = p
            r[k] = g
            lap_s += fastest[k] * g / 100
        r["GapS"] = lap_s
        rows.append(r)
    df = pd.DataFrame(rows).set_index("Driver")
    # Re-base so the fastest predicted car is at 0 in each sector (the same shift for
    # every driver, so the order does not change).
    for k in SECTORS:
        df[k] -= df[k].min()
    df["GapS"] -= df["GapS"].min()
    df = df.sort_values("GapS")
    df["Pos"] = range(1, len(df) + 1)
    df.attrs["fastest"] = {k: float(fastest[k]) for k in SECTORS}
    return df


def score(predicted: list[str], actual: list[str]) -> dict:
    """Pole right, mean position error, rank correlation and Q3 (top-10) overlap."""
    common = [d for d in actual if d in predicted]
    pa = {d: i for i, d in enumerate(common)}
    pp = {d: i for i, d in enumerate([d for d in predicted if d in pa])}
    a = np.array([pa[d] for d in common]); p = np.array([pp[d] for d in common])
    rho = float(np.corrcoef(a, p)[0, 1]) if len(common) > 2 else np.nan
    return {
        "PoleRight": bool(predicted[0] == actual[0]),
        "MeanPosError": float(np.mean(np.abs(a - p))),
        "RankCorr": rho,
        "Top10Overlap": len(set(predicted[:10]) & set(actual[:10])),
    }


# ---------------------------------------------------------------- real data (network)

def load_sector_session(year: int, event: str, session: str) -> pd.DataFrame:
    from .tracinginsights import _session_file

    d = _session_file(year, event, session, "session_laptimes.json", ".ti-cache")
    return pd.DataFrame() if d is None else normalize_sector_laps(d)


def circuit_profile(year: int, event: str) -> pd.DataFrame | None:
    """Sector layout profile from FP1's fastest valid lap and the circuit's section bands."""
    from .tracinginsights import _session_file

    corners = _session_file(year, event, "Practice 1", "corners.json", ".ti-cache")
    if not corners or not corners.get("SectionType"):
        return None  # no curated sections for this circuit (e.g. Las Vegas, Madrid)
    bands = list(zip(corners["SectionType"], corners["SectionStartPercent"], corners["SectionEndPercent"]))
    laps = load_sector_session(year, event, "Practice 1")
    laps = valid_push_laps(laps).dropna(subset=["LapTimeS", "S1", "S2", "S3"]).sort_values("LapTimeS")
    for r in laps.head(5).itertuples():  # telemetry is occasionally missing: try the next lap
        tel = _session_file(year, event, "Practice 1", f"{r.Driver}/{int(r.LapNumber)}_tel.json", ".ti-cache")
        if tel and "tel" in tel and len(tel["tel"].get("time", [])) > 10:
            return sector_profile(tel["tel"]["time"], tel["tel"]["distance"], r.S1, r.S2, bands)
    return None


def season_history(year: int, before_round: int | None = None) -> pd.DataFrame:
    """Qualifying sector gaps of every completed weekend, with each sector's layout profile."""
    from .tracinginsights import event_round, season_events

    rows = []
    for event in season_events(year):
        rnd = event_round(year, event)
        if rnd is None or (before_round is not None and rnd >= before_round):
            continue
        prof = None
        for session in ("Qualifying", "Sprint Qualifying"):
            laps = load_sector_session(year, event, session)
            if laps.empty or is_wet(laps):
                continue
            if prof is None:
                prof = circuit_profile(year, event)
            g = sector_gaps(best_sectors(laps))
            for drv, r in g.iterrows():
                for k in SECTORS:
                    if np.isfinite(r[k]):
                        shares = prof.loc[k, list(SECTION_TYPES)].to_dict() if prof is not None else \
                            dict.fromkeys(SECTION_TYPES, np.nan)
                        rows.append({"Event": event, "Session": session, "Round": rnd, "Driver": drv,
                                     "Team": r["Team"], "Sector": k, "Gap": r[k], **shares})
    return pd.DataFrame(rows)


def weekend_push_sessions(year: int, event: str, include_sprint_quali: bool = True) -> list[pd.DataFrame]:
    sessions = [load_sector_session(year, event, s) for s in PUSH_SESSIONS]
    if include_sprint_quali:
        sessions.append(load_sector_session(year, event, "Sprint Qualifying"))
    return [s for s in sessions if len(s)]


def similar_sectors(history: pd.DataFrame, profile: pd.DataFrame, n: int = 3) -> pd.DataFrame:
    """The ``n`` most similar earlier sectors to each target sector, for the report."""
    h = history.dropna(subset=list(SECTION_TYPES)).drop_duplicates(["Event", "Sector"])
    rows = []
    for k in SECTORS:
        sims = h.apply(lambda r: similarity(profile.loc[k], r), axis=1)
        top = h.assign(Sim=sims).sort_values("Sim", ascending=False).head(n)
        rows.append({"Sector": k, "Most similar": ", ".join(
            f"{e.replace(' Grand Prix', '')} {s} ({v:.0%})" for e, s, v in zip(top["Event"], top["Sector"], top["Sim"]))})
    return pd.DataFrame(rows)
