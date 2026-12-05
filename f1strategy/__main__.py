"""Command line entry point.

    python -m f1strategy --year 2025 --gp Monza                 # TracingInsights data, no login
    python -m f1strategy --year 2025 --gp Monza --source fastf1 # needs an F1TV login (FastF1 3.9+)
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
    p.add_argument("--out", default="reports", help="output folder (default: reports)")
    a = p.parse_args(argv)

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


if __name__ == "__main__":
    main()
