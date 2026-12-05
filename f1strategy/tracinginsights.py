"""Load race laps from the TracingInsights public data repositories.

Since 2026, Formula 1's live-timing archive (which FastF1 reads) requires an
F1TV login. TracingInsights publishes the same per-lap timing data as free JSON
files on GitHub (https://github.com/TracingInsights, Apache-2.0 licence), one
repository per season, so no account is needed.

Each session is one file (``session_laptimes.json``, every driver's laps); the
older per-driver files are used as a fallback. Files are downloaded once and
cached under ``.ti-cache/``.
"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote

import pandas as pd

from .data import COLUMNS

RAW = "https://raw.githubusercontent.com/TracingInsights/{year}/main/{path}"
API = "https://api.github.com/repos/TracingInsights/{year}/contents/{path}"

# Common short names -> official event names used as folder names.
ALIASES = {
    "bahrain": "Bahrain Grand Prix", "sakhir": "Bahrain Grand Prix",
    "saudi": "Saudi Arabian Grand Prix", "jeddah": "Saudi Arabian Grand Prix",
    "australia": "Australian Grand Prix", "melbourne": "Australian Grand Prix",
    "japan": "Japanese Grand Prix", "suzuka": "Japanese Grand Prix",
    "china": "Chinese Grand Prix", "shanghai": "Chinese Grand Prix",
    "miami": "Miami Grand Prix", "imola": "Emilia Romagna Grand Prix",
    "monaco": "Monaco Grand Prix", "canada": "Canadian Grand Prix", "montreal": "Canadian Grand Prix",
    "spain": "Spanish Grand Prix", "barcelona": "Spanish Grand Prix", "madrid": "Spanish Grand Prix",
    "austria": "Austrian Grand Prix", "spielberg": "Austrian Grand Prix",
    "britain": "British Grand Prix", "silverstone": "British Grand Prix",
    "belgium": "Belgian Grand Prix", "spa": "Belgian Grand Prix",
    "hungary": "Hungarian Grand Prix", "budapest": "Hungarian Grand Prix",
    "netherlands": "Dutch Grand Prix", "zandvoort": "Dutch Grand Prix",
    "italy": "Italian Grand Prix", "monza": "Italian Grand Prix",
    "azerbaijan": "Azerbaijan Grand Prix", "baku": "Azerbaijan Grand Prix",
    "singapore": "Singapore Grand Prix", "usa": "United States Grand Prix", "austin": "United States Grand Prix",
    "mexico": "Mexico City Grand Prix", "brazil": "São Paulo Grand Prix", "interlagos": "São Paulo Grand Prix",
    "las vegas": "Las Vegas Grand Prix", "vegas": "Las Vegas Grand Prix",
    "qatar": "Qatar Grand Prix", "lusail": "Qatar Grand Prix",
    "abu dhabi": "Abu Dhabi Grand Prix", "yas marina": "Abu Dhabi Grand Prix",
}

# Used only if the GitHub listing API is unavailable (rate limit, firewall).
FALLBACK_DRIVERS = [
    "VER", "TSU", "HAD", "LAW", "NOR", "PIA", "LEC", "HAM", "RUS", "ANT", "ALO", "STR",
    "GAS", "DOO", "COL", "OCO", "BEA", "ALB", "SAI", "HUL", "BOR", "PER", "BOT", "LIN",
]


def event_name(gp: str, year: int | None = None) -> str:
    key = gp.strip().lower()
    if year is not None and year >= 2026 and key in ("barcelona", "catalunya"):
        return "Barcelona Grand Prix"  # from 2026 the Spanish Grand Prix is in Madrid
    return ALIASES.get(key, gp.strip())


def _get(url: str):
    import requests  # installed with fastf1

    r = requests.get(url, timeout=30, headers={"User-Agent": "f1-strategy-lab"})
    return r


def _drivers(year: int, event: str, session: str = "Race") -> list[str]:
    r = _get(API.format(year=year, path=quote(f"{event}/{session}")))
    if r.status_code == 200:
        return sorted(item["name"] for item in r.json() if item.get("type") == "dir")
    return FALLBACK_DRIVERS


def _session_file(year: int, event: str, session: str, name: str, cache_dir) -> dict | None:
    """One session-level JSON file, from the cache or downloaded. None if not published."""
    f = Path(cache_dir) / str(year) / event / session / name
    if not f.exists():
        r = _get(RAW.format(year=year, path=quote(f"{event}/{session}/{name}")))
        if r.status_code != 200:
            return None
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(r.text)
    return json.loads(f.read_text())


def load_session_ti(year: int, gp: str, session: str = "Race",
                    cache_dir: str | Path = ".ti-cache") -> pd.DataFrame:
    """Lap table for one session ("Race", "Sprint", "Practice 1", "Practice 2", "Practice 3").

    Returns an empty frame if the session was not published (e.g. no FP2 on a sprint weekend).
    """
    event = event_name(gp, year)
    d = _session_file(year, event, session, "session_laptimes.json", cache_dir)
    if d is not None:
        return normalize_ti_laps(d).sort_values(["Driver", "LapNumber"]).reset_index(drop=True)

    # Fallback for races only: one file per driver (needs the GitHub listing API, limited to
    # 60 calls an hour). Other sessions always have a session file when they were published,
    # so a missing one means the session did not happen (e.g. no FP2 on a sprint weekend).
    if session != "Race":
        return pd.DataFrame(columns=COLUMNS)
    cache = Path(cache_dir) / str(year) / event / session
    frames = []
    for drv in _drivers(year, event, session):
        f = cache / f"{drv}.json"
        if not f.exists():
            r = _get(RAW.format(year=year, path=quote(f"{event}/{session}/{drv}/laptimes.json")))
            if r.status_code != 200:
                continue
            cache.mkdir(parents=True, exist_ok=True)
            f.write_text(r.text)
        frames.append(normalize_ti_laps(json.loads(f.read_text())))
    if not frames:
        return pd.DataFrame(columns=COLUMNS)
    return pd.concat(frames, ignore_index=True).sort_values(["Driver", "LapNumber"]).reset_index(drop=True)


def session_info(year: int, gp: str, session: str = "Race", cache_dir: str | Path = ".ti-cache") -> dict | None:
    """Session metadata (round number, scheduled laps, start time). None if not published."""
    return _session_file(year, event_name(gp, year), session, "session_info.json", cache_dir)


def season_events(year: int, cache_dir: str | Path = ".ti-cache") -> list[str]:
    """Grand Prix folder names for a season (one GitHub API call, cached)."""
    f = Path(cache_dir) / str(year) / "events.json"
    if not f.exists():
        r = _get(API.format(year=year, path=""))
        if r.status_code != 200:
            return sorted(set(ALIASES.values()))
        names = sorted(i["name"] for i in r.json() if i.get("type") == "dir" and i["name"].endswith("Grand Prix"))
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(names))
    return json.loads(f.read_text())


def event_round(year: int, gp: str, cache_dir: str | Path = ".ti-cache") -> int | None:
    """Round number in the season. The race file is read first: practice files are
    occasionally wrong (2026 Miami FP1 says round 6, the race says round 4)."""
    for session in ("Race", "Practice 1", "Sprint Qualifying"):
        info = session_info(year, gp, session, cache_dir)
        if info:
            try:
                return int(info["session_info"]["Meeting"]["Number"])
            except (KeyError, TypeError, ValueError):
                return None
    return None


def load_race_ti(year: int, gp: str, cache_dir: str | Path = ".ti-cache") -> tuple[pd.DataFrame, dict]:
    event = event_name(gp, year)
    laps = load_session_ti(year, gp, "Race", cache_dir)
    if laps.empty:
        raise SystemExit(
            f"No race data found for '{event}' {year}. Check the name matches a folder at "
            f"https://github.com/TracingInsights/{year} (e.g. 'Italian Grand Prix' or 'Monza')."
        )
    meta = {"year": year, "event": event, "total_laps": int(laps["LapNumber"].max()),
            "source": "TracingInsights (F1 timing data)"}
    return laps, meta


def _num(v):
    return None if v in (None, "None", "") else v


def normalize_ti_laps(d: dict) -> pd.DataFrame:
    """Convert one driver's TracingInsights laptimes.json into the standard frame."""
    raw = pd.DataFrame({k: d[k] for k in ("drv", "team", "lap", "time", "sesT", "stint",
                                          "compound", "life", "pos", "pin", "pout", "status")})
    raw = raw.apply(lambda col: col.map(_num))
    df = pd.DataFrame({
        "Driver": raw["drv"].astype(str),
        "Team": raw["team"].astype(str),
        "LapNumber": raw["lap"].astype(int),
        "LapTimeS": pd.to_numeric(raw["time"], errors="coerce"),
        "RaceTimeS": pd.to_numeric(raw["sesT"], errors="coerce"),
        "Stint": pd.to_numeric(raw["stint"], errors="coerce"),
        "Compound": raw["compound"].astype(str).str.upper(),
        "TyreLife": pd.to_numeric(raw["life"], errors="coerce"),
        "Position": pd.to_numeric(raw["pos"], errors="coerce"),
        "IsPitInLap": raw["pin"].notna(),
        "IsPitOutLap": raw["pout"].notna(),
        "TrackStatus": raw["status"].astype(str),
    })
    return df[COLUMNS]
