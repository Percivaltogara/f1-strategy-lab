# F1 Strategy Lab

**When should a car pit, and was the undercut worth it?** This project turns real Formula 1 lap timing into a tyre-wear model, an undercut scorecard and a pit-window optimiser, and writes up a one-page strategy report for any race.

> Built by **Percival Togara**, Revenue Analyst at Hyatt Regency Harare.
> Race strategy and hotel revenue management solve the same problem: **pay a known cost now to stop a cost that grows every day you wait.**

```bash
python3 -m venv .venv && source .venv/bin/activate   # Python 3.9+
pip install --upgrade pip
pip install --prefer-binary -e .   # use ready-made packages, no compiling
python -m f1strategy --year 2025 --gp Monza
```

Each run writes `reports/<race>/README.md`, with four charts, the fitted model tables and auto-generated key findings. See the full [2025 Italian Grand Prix report](reports/2025-italian-grand-prix/README.md).

---

## Headline results: 2025 Italian Grand Prix (Monza)

| Finding | Result |
|---|---|
| Best plan, modelled | One stop, medium then hard, pitting around lap 24 |
| Most common plan, actual | Medium then hard (11 of 19 drivers) |
| Pit window | Any lap from 15 to 38 costs under 2 s against the optimum. Real medium-to-hard stops fell between laps 18 and 38 |
| Tyre wear | Low: medium +0.026 s/lap, hard +0.016 s/lap. Medium about 0.17 s faster than hard on fresh tyres |
| Pit stop cost | About 24.6 s under green flag |

**What this means:** Monza was a low-wear, one-stop race. The flat pit window meant timing cost almost nothing, so teams could time the stop around traffic and track position rather than tyre life.

**The McLaren pit-stop swap, seen in the data.** On lap 44, Piastri ran 3.7 s behind Norris. McLaren pitted Piastri first on lap 45 and Norris on lap 46, and a slow stop dropped Norris to 2.1 s *behind* his teammate. That is a 5.8 s swing in one stop exchange. The lap-by-lap positions then show the two cars swapping back on lap 49, when McLaren ordered Piastri to return the place. It is a good reminder that strategy models describe the time cost of a decision, while execution and team policy decide the outcome.

## What it does

| Question | Method | Output |
|---|---|---|
| How fast does each tyre wear? | Compare every car **on the same lap**, so fuel burn, track grip and wind cancel out. A regression with driver and lap effects then isolates tyre age per compound | Seconds lost per lap of tyre age, plus raw pace gap between compounds |
| What does a pit stop cost? | In-lap + out-lap minus two typical laps, green-flag stops only | Median pit-lane loss (s) |
| Did the undercut work? | Every stop made from within 3.5 s of the car ahead, scored once both cars have stopped | Time gained or lost per battle |
| What was the optimal plan? | Enumerates every legal one-stop and two-stop plan using the fitted model | Best compound mix, pit laps and the cost of getting it wrong |
| How sure are we? | Re-optimises with wear at 60% to 150% of the measured rate; compounds with too little data are flagged and left out | Whether the call survives model error |

## Charts (Monza 2025)

**Strategies raced**

![Strategy chart](docs/img/strategy.png)

**Tyre wear.** Lines are the median lap time at each tyre age, compared with all cars on the same lap. Note the medium's sharp drop-off after about 30 laps. A straight-line model averages over it, and that's a known limit (see below).

![Degradation chart](docs/img/degradation.png)

**Pit window.** The flat bottom is the key insight: in a low-wear race, the exact pit lap barely matters.

![Pit window chart](docs/img/pit_window.png)

## The revenue-management parallel

| F1 strategy | Hotel revenue management |
|---|---|
| Tyre wear: a cost that grows every lap | Unsold rooms: demand that disappears as arrival gets closer |
| Pit stop: a fixed, known cost | Rate change or promotion: a known cost in revenue per room |
| Pit window: when the growing cost exceeds the fixed one | Pricing decision: when to move rate, open or close a channel |
| Same-lap comparison removes fuel and track effects | Comparing against the comp set on the same stay date removes seasonality and events |
| Undercut: act before your competitor does | Moving rate before the competitive set does |
| "Too little data" flag on soft tyres | Not trusting a forecast built on a handful of bookings |

The skills carry straight over: cleaning noisy operational data, fitting a model you can explain, optimising a decision, and being honest about what the data can't tell you.

## Data sources

- **TracingInsights (default, free, no login).** Per-lap timing published as open JSON at [github.com/TracingInsights](https://github.com/TracingInsights) under the Apache-2.0 licence, derived from the official F1 timing feed. Files are cached in `.ti-cache/` after the first download.
- **FastF1 (optional).** `--source fastf1`. Since 2026, Formula 1's timing archive requires an F1TV account, which needs FastF1 3.9+ (Python 3.10+) and a login.
- **Synthetic demo.** `--demo` generates a race with known tyre parameters, used by the tests to check the model recovers the truth.

## Project structure

```
f1strategy/
  tracinginsights.py  download + normalise TracingInsights lap data (default source)
  data.py             FastF1 loader, representative-lap filter, pit stops, pit loss
  degradation.py      same-lap regression: driver + lap effects, per-compound wear and pace
  undercut.py         undercut / overcut evaluator
  simulate.py         one- and two-stop optimiser, sensitivity analysis
  plots.py            README-ready charts
  report.py           end-to-end report builder
  synthetic.py        synthetic race with known ground truth (tests and demo)
reports/              generated race reports
tests/                pytest suite, runs offline
```

## Assumptions and limits

- Tyre wear is modelled as **linear** in tyre age. Real tyres can fall off a cliff late in a stint (visible for the medium at Monza after about 30 laps), so the optimiser can favour stints longer than a real team would run.
- Because wear is linear, the **order of stints does not change total time** (medium then hard = hard then medium). Real teams also weigh track position, tyre warm-up and safety-car risk.
- A compound needs at least **60 laps across 4 stints** to be used by the optimiser. Thinner data is reported but flagged.
- A negative measured wear rate means wear was too small to detect; the optimiser treats it as zero.
- Laps under safety car, VSC or yellow flags, plus lap 1, in- and out-laps, and laps slower than 107% of a driver's median, are excluded from the tyre model.
- The undercut test uses a 3.5 s gap threshold, so battles just outside it are not scored. The Monza McLaren exchange began at 3.7 s and is described above rather than in the automatic table.

## Running the tests

```bash
pip install --prefer-binary -e ".[dev]"
pytest -q
```

The 15 tests check that the model recovers known tyre parameters from synthetic races, including when the whole track speeds up. They also check that thin compounds are excluded, that the undercut logic is right on hand-built cases, and that the data loaders parse correctly. CI runs them on every push.

This project is unofficial and not associated with the Formula 1 companies.
