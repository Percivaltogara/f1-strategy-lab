"""Command line entry point.

    python -m f1strategy --year 2025 --gp Monza                 # TracingInsights data, no login
    python -m f1strategy --year 2025 --gp Monza --source fastf1 # needs an F1TV login (FastF1 3.9+)
    python -m f1strategy --year 2026 --gp "Abu Dhabi" --pre-race  # prediction from practice only
    python -m f1strategy --year 2026 --gp "Abu Dhabi" --quali     # predicted qualifying order
    python -m f1strategy --demo
"""

from __future__ import annotations

import argparse

from .report import build_report


def main(argv=None):
    p = argparse.ArgumentParser(prog="f1strategy", description="F1 race strategy report")
    p.add_argument("--year", type=int, help="season, e.g. 2025")
    p.add_argument("--gp", help="Grand Prix name or round number, e.g. Monza or 16")
    p.add_argument("--source", choices=["tracinginsights", "fastf1"], default="tracinginsights",
                   help="where to get lap data (default: tracinginsights, free, no login)")
    p.add_argument("--demo", action="store_true", help="run on a synthetic race (no internet needed)")
    p.add_argument("--pre-race", action="store_true",
                   help="predict the strategy from practice sessions (TracingInsights only)")
    p.add_argument("--quali", action="store_true",
                   help="predict the qualifying order from practice and similar sectors (TracingInsights only)")
    p.add_argument("--laps", type=int, help="race distance for --pre-race, if it cannot be looked up")
    p.add_argument("--out", default="reports", help="output folder (default: reports)")
    a = p.parse_args(argv)

    if a.quali:
        if not (a.year and a.gp):
            p.error("--quali needs --year and --gp")
        return _quali(a, p)

    if a.pre_race:
        if not (a.year and a.gp):
            p.error("--pre-race needs --year and --gp")
        return _pre_race(a, p)

    if a.demo:
        from .synthetic import make_race
        laps, meta = make_race()
    else:
        if not (a.year and a.gp):
            p.error("give --year and --gp, or use --demo")
        if a.source == "fastf1":
            from .data import load_race
            gp = int(a.gp) if a.gp.isdigit() else a.gp
            laps, meta = load_race(a.year, gp)
        else:
            from .tracinginsights import load_race_ti
            laps, meta = load_race_ti(a.year, a.gp)

    out = build_report(laps, meta, a.out)
    print(f"Report written to {out}/README.md")


def _pre_race(a, p):
    from .practice import calibrate, load_practice, race_setup
    from .report import build_prerace_report
    from .tracinginsights import event_name, event_round

    event = event_name(a.gp, a.year)
    practice = load_practice(a.year, event)
    if practice.empty:
        p.error(f"no practice data published yet for {event} {a.year}")
    setup = race_setup(a.year, event, a.laps)
    if not setup["total_laps"]:
        p.error("race distance unknown (no race here last year): pass --laps")
    print("Calibrating on this season's completed races (first run downloads them)...")
    cal = calibrate(a.year, before_round=event_round(a.year, event), exclude=event)
    meta = {"year": a.year, "event": event, "total_laps": setup["total_laps"],
            "source": "TracingInsights (F1 timing data)", "pit_loss_source": setup["pit_loss_source"]}
    out = build_prerace_report(practice, meta, cal, setup["pit_loss_s"], a.out)
    print(f"Prediction written to {out}/README.md")


def _quali(a, p):
    from .quali import (circuit_profile, history_gaps, load_sector_session, practice_gaps, predict,
                        season_history, similar_sectors, weekend_push_sessions)
    from .report import build_quali_report
    from .tracinginsights import event_name, event_round

    event = event_name(a.gp, a.year)
    sessions = weekend_push_sessions(a.year, event)
    if not sessions:
        p.error(f"no practice data published yet for {event} {a.year}")
    rnd = event_round(a.year, event)
    last = sessions[-1]  # drivers in the latest session are the ones who will qualify
    drivers = last.dropna(subset=["Team"]).groupby("Driver")["Team"].first()
    print("Building this season's qualifying history (first run downloads it)...")
    history = season_history(a.year, before_round=rnd)
    profile = circuit_profile(a.year, event)
    prac, fastest = practice_gaps(sessions)
    hist = history_gaps(history, profile, rnd or 99, drivers)
    pred = predict(prac, hist, fastest).assign(Team=drivers)
    similar = similar_sectors(history, profile) if profile is not None else None
    meta = {"year": a.year, "event": event, "source": "TracingInsights (F1 timing data)"}
    out = build_quali_report(pred, prac, hist, profile, similar, meta, a.out)
    if len(load_sector_session(a.year, event, "Qualifying")):
        print("Note: qualifying has already been run, so this is a hindsight check, not a prediction.")
    print(f"Prediction written to {out}/README.md")


if __name__ == "__main__":
    main()
