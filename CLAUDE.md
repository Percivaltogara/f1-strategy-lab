# F1 Strategy Lab: notes for Claude Code

Purpose: a public portfolio project for Percy (Revenue Analyst) showing data cleaning, modelling, optimisation and clear communication. Audience: hiring managers in hotel revenue management, so keep the README readable for non-F1 people and keep the revenue-management parallel.

- Python 3.9+ (Percy runs macOS system Python 3.9), pandas/numpy/matplotlib, FastF1 for data. Package lives in `f1strategy/`.
- All lap data flows through the standard frame defined in `f1strategy/data.py` (`COLUMNS`).
- Tests must run offline: use `f1strategy.synthetic.make_race`, never network calls. Run `pytest -q` before committing.
- Default data source is TracingInsights (free, no login): `python -m f1strategy --year 2025 --gp Monza`. FastF1 now needs an F1TV login (`--source fastf1`).
- README charts in `docs/img/` come from the real Monza 2025 report; regenerate with the command above and copy from `reports/`. `--demo` is synthetic and for testing only.
- Before claiming anything about a real race in the README, check it against the data (and news reports for events like team orders).
- Charts: compound colours are in `plots.COMPOUND_COLORS`; every chart names compounds in text too.
- Keep modelling choices explainable over clever. Document any new assumption in the README "Assumptions and limits" section.
