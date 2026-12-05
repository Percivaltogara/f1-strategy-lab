"""Data layer for the Streamlit app (and the command line): no Streamlit imports here.

The app shows reports. A report folder already in ``reports/`` (committed with
the repository) is used as it is, so the featured race opens without
downloading anything. Any other race is built on request into ``.app-cache/``.
The what-if controls re-run the optimiser from numbers saved in each report.
"""

from __future__ import annotations

import io
import json
import re
from pathlib import Path

import pandas as pd

from .degradation import CompoundModel
from .report import slug

ROOT = Path(__file__).resolve().parent.parent
REPORTS = ROOT / "reports"
APP_CACHE = ROOT / ".app-cache"
KINDS = {"race": "", "prerace": "-prerace", "quali": "-quali"}
SOURCE = "TracingInsights (F1 timing data)"


class NotReady(Exception):
    """The data for this report has not been published yet (shown to the user as is)."""


# ---------------------------------------------------------------- building reports (network)

def run_race(year: int, gp: str, out: Path) -> Path:
    from .report import build_report
    from .tracinginsights import event_name, load_session_ti

    event = event_name(gp, year)
    laps = load_session_ti(year, event, "Race")
    if laps.empty:
        raise NotReady(f"The {year} {event} race hasn't been published yet.")
    meta = {"year": year, "event": event, "total_laps": int(laps["LapNumber"].max()), "source": SOURCE}
    return build_report(laps, meta, out)


def run_prerace(year: int, gp: str, out: Path, laps: int | None = None) -> Path:
    from .practice import calibrate, load_practice, race_setup
    from .report import build_prerace_report
    from .tracinginsights import event_name, event_round

    event = event_name(gp, year)
    practice = load_practice(year, event)
    if practice.empty:
        raise NotReady(f"No practice data has been published yet for {event} {year}.")
    setup = race_setup(year, event, laps)
    if not setup["total_laps"]:
        raise NotReady("The race distance is unknown (there was no race here last year). Pass the laps.")
    cal = calibrate(year, before_round=event_round(year, event), exclude=event)
    meta = {"year": year, "event": event, "total_laps": setup["total_laps"], "source": SOURCE,
            "pit_loss_source": setup["pit_loss_source"]}
    return build_prerace_report(practice, meta, cal, setup["pit_loss_s"], out)


def run_quali(year: int, gp: str, out: Path) -> Path:
    from .quali import (circuit_profile, history_gaps, practice_gaps, predict, season_history,
                        similar_sectors, weekend_push_sessions)
    from .report import build_quali_report
    from .tracinginsights import event_name, event_round

    event = event_name(gp, year)
    sessions = weekend_push_sessions(year, event)
    if not sessions:
        raise NotReady(f"No practice data has been published yet for {event} {year}.")
    rnd = event_round(year, event)
    drivers = sessions[-1].dropna(subset=["Team"]).groupby("Driver")["Team"].first()  # who will qualify
    history = season_history(year, before_round=rnd)
    profile = circuit_profile(year, event)
    prac, fastest = practice_gaps(sessions)
    hist = history_gaps(history, profile, rnd or 99, drivers)
    pred = predict(prac, hist, fastest).assign(Team=drivers)
    similar = similar_sectors(history, profile) if profile is not None else None
    meta = {"year": year, "event": event, "source": SOURCE}
    return build_quali_report(pred, prac, hist, profile, similar, meta, out)


RUNNERS = {"race": run_race, "prerace": run_prerace, "quali": run_quali}


def build(year: int, gp: str, kind: str) -> Path:
    """Build a report into the app cache (downloads data on first use)."""
    APP_CACHE.mkdir(exist_ok=True)
    return RUNNERS[kind](year, gp, APP_CACHE)


# ---------------------------------------------------------------- reading reports (offline)

def report_dir(year, event: str, kind: str) -> Path | None:
    """The saved report folder for this race, committed or cached, if there is one."""
    name = slug({"year": year, "event": event}) + KINDS[kind]
    for root in (REPORTS, APP_CACHE):
        d = root / name
        if (d / "README.md").exists():
            return d
    return None


def load_json(folder: Path, name: str) -> dict:
    f = folder / name
    return json.loads(f.read_text()) if f.exists() else {}


def report_markdown(folder: Path) -> str:
    """The report's README without its images (the app draws those itself)."""
    text = (folder / "README.md").read_text()
    return re.sub(r"^!\[.*\]\(.*\)\s*$", "", text, flags=re.M)


def prerace_models(summary: dict) -> dict[str, CompoundModel]:
    """Rebuild the predicted tyre model from a pre-race summary.json."""
    models = {}
    for r in summary.get("models", []):
        wear = r.get("predicted_wear")
        usable = wear is not None and wear == wear
        models[r["compound"]] = CompoundModel(
            r["compound"], float(wear) if usable else float("nan"), float(r.get("pace_vs_hard_s") or 0.0),
            int(r.get("long_run_laps") or 0), int(r.get("long_runs") or 0), usable=bool(usable))
    return models


def what_if(models: dict[str, CompoundModel], total_laps: int, pit_loss: float, deg_scale: float = 1.0):
    """Re-run the optimiser with scaled tyre wear and a different pit stop cost."""
    from .simulate import best_plans, enumerate_plans

    plans = enumerate_plans(models, total_laps, pit_loss, deg_scale=deg_scale)
    top = best_plans(plans)
    best = top.iloc[0]
    same = plans[(plans["Stops"] == best["Stops"]) & (plans["Mix"] == best["Mix"])]
    window = None
    if best["Stops"] == 1:
        ok = sorted(p[0] for p in same.loc[same["DeltaS"] <= 2.0, "PitLaps"])
        window = (ok[0], ok[-1])
    return plans, top, window


def requali(summary: dict, weight: float) -> pd.DataFrame:
    """Re-weight practice against history and return the predicted qualifying order."""
    from .quali import predict

    prac = pd.DataFrame.from_dict(summary.get("practice_gaps") or {}, orient="index", dtype=float)
    hist = pd.DataFrame.from_dict(summary["history_gaps"], orient="index", dtype=float)
    fastest = pd.Series(summary["fastest_s"], dtype=float)
    pred = predict(prac, hist, fastest, weight)
    return pred.assign(Team=pd.Series(summary["teams"]))


def figure_png(draw, *args) -> bytes:
    """Run one of the ``plots`` functions into memory instead of a file."""
    buf = io.BytesIO()
    draw(*args, buf)
    return buf.getvalue()


def accuracy_reports() -> list[tuple[str, str]]:
    """(title, markdown) for every back-test table in reports/."""
    out = []
    for name, title in (("validation-2025.md", "Race model vs what teams raced, 2025"),
                        ("prerace-validation-2026.md", "Pre-race strategy predictions, 2026"),
                        ("quali-validation-2026.md", "Qualifying estimator, 2026")):
        f = REPORTS / name
        if f.exists():
            body = f.read_text().split("\n", 1)[1]  # drop the file's own title
            out.append((title, body))
    return out


def session_status(year: int, event: str) -> dict[str, bool]:
    """Which sessions of the weekend have been published (one small file each, cached)."""
    from .tracinginsights import session_info

    out = {}
    for s in ("Practice 1", "Qualifying", "Race"):
        try:
            out[s] = session_info(year, event, s) is not None
        except Exception:  # offline: say unknown as not published
            out[s] = False
    return out


def events(year: int) -> list[str]:
    """Grand Prix names for the picker: the season list, plus any race with a saved report."""
    from .tracinginsights import ALIASES, season_events

    try:
        names = set(season_events(year))
    except Exception:  # offline
        names = set(ALIASES.values())
    for d in list(REPORTS.glob(f"{year}-*")) + list(APP_CACHE.glob(f"{year}-*")):
        meta = load_json(d, "summary.json").get("meta") or load_json(d, "quali_summary.json").get("meta")
        if meta:
            names.add(meta["event"])
    return sorted(names)
