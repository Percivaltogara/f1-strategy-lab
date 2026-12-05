# F1 Strategy Lab

**When should a car pit, and was the undercut worth it?** This project answers those questions with real Formula 1 timing data. It turns raw lap times into a tyre-wear model, an undercut scorecard and a pit-window optimiser, and writes up a one-page strategy report for any race.

> Built by **Percival Togara**, Revenue Analyst at Hyatt Regency Harare.
> Race strategy and hotel revenue management solve the same problem: **pay a known cost now to stop a cost that grows every day you wait.**

```bash
python3 -m venv .venv && source .venv/bin/activate   # Python 3.9+
pip install --upgrade pip
pip install --prefer-binary -e .   # use ready-made packages, no compiling
python -m f1strategy --year 2025 --gp Monza      # real race via FastF1
python -m f1strategy --demo                      # synthetic race, no internet needed
```

Each run writes `reports/<race>/README.md`, with four charts, the fitted model tables and auto-generated key findings.

---

## What it does

| Question | Method | Output |
|---|---|---|
| How fast does each tyre compound wear? | Fuel-corrected lap times, demeaned within each stint so that driver and car pace cancel out, then a least-squares slope for each compound | Seconds lost per lap of tyre age, plus raw pace offset between compounds |
| What does a pit stop cost? | In-lap + out-lap minus two typical laps, using green-flag stops only | Median pit-lane loss (s) |
| Did the undercut work? | Finds every stop made from within 3.5 s of the car ahead, and reads the gap once both cars have stopped | Time gained or lost per battle, success rate, gain by response delay |
| What was the optimal plan? | Enumerates every legal one-stop and two-stop plan using the fitted model | Best compound mix, pit laps and the time cost of getting it wrong |
| How sure are we? | Re-optimises with tyre wear at 60% to 150% of the measured rate | Whether the call survives model error |

## Example output

> The charts below come from the built-in **synthetic demo race** (`--demo`), which has known tyre parameters, so the models can be checked against ground truth. Run any real race to produce the same report on live data.

**Strategies raced**

![Strategy chart](docs/img/strategy.png)

**Tyre degradation.** The model recovers the true wear rates it was given (soft 0.090, medium 0.055, hard 0.030 s/lap), to within about 0.01 s/lap across 10 random races.

![Degradation chart](docs/img/degradation.png)

**Pit window.** Each curve shows the race time lost by pitting on the wrong lap. A flat bottom means the call is forgiving; a steep one means timing matters.

![Pit window chart](docs/img/pit_window.png)

**Undercut battles**

![Undercut chart](docs/img/undercuts.png)

## The revenue-management parallel

| F1 strategy | Hotel revenue management |
|---|---|
| Tyre wear: a cost that grows every lap | Unsold rooms: demand that disappears every day closer to arrival |
| Pit stop: a fixed, known cost | Rate change or promotion: a known cost in revenue per room |
| Pit window: when the growing cost exceeds the fixed one | Pricing decision: when to move rate, open or close a channel |
| Undercut: act before your competitor does | Moving rate before the competitive set does |
| Sensitivity to wear estimate | Sensitivity to the demand forecast |

The core skills carry straight over: cleaning noisy operational data, fitting a simple model you can explain, optimising a decision, and being honest about uncertainty.

## Project structure

```
f1strategy/
  data.py          load from FastF1, normalise, filter representative laps, pit loss
  degradation.py   fuel correction + per-compound tyre-wear model
  undercut.py      undercut / overcut evaluator
  simulate.py      one- and two-stop optimiser, sensitivity analysis
  plots.py         README-ready charts
  report.py        end-to-end report builder
  synthetic.py     synthetic race with known ground truth (tests and demo)
tests/             pytest suite, runs offline against synthetic data
```

## Assumptions and limits

- Fuel effect is a fixed **0.03 s per lap** of fuel on board, a commonly used public estimate.
- Tyre wear is modelled as **linear** in tyre age. Real tyres can "fall off a cliff" late in a stint, so the optimiser may run stints longer than a real team would.
- Because wear is linear, the **order of stints does not change the total time** (medium then hard costs the same as hard then medium). Real teams also weigh track position, tyre warm-up and safety-car risk.
- Laps under safety car, VSC or yellow flags, plus in- and out-laps and laps slower than 107% of a driver's median, are excluded from the tyre model.
- The undercut test compares gaps from FastF1 session timing. It flags battles affected by a safety car rather than scoring them.

## Running the tests

```bash
pip install --prefer-binary -e ".[dev]"
pytest -q
```

The tests check that the models recover known parameters from synthetic races, and that the undercut logic and optimiser give the right answer on hand-built cases. CI runs them on every push.

## Data

Race data comes from the [FastF1](https://github.com/theOehrly/Fast-F1) library. This project is unofficial and not associated with Formula 1 companies.
