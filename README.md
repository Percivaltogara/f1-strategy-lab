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

### Interactive app

```bash
pip install --prefer-binary -e ".[app]"
streamlit run streamlit_app.py
```

Pick a season and Grand Prix in the sidebar. Four tabs follow the project's four questions: **Race review** (what happened), **Pre-race strategy** (the predicted plan, with what-if sliders for tyre wear and pit stop cost that re-run the optimiser live), **Qualifying** (the predicted order sector by sector, with a slider for how much to trust this weekend's practice), and **Model accuracy** (every back-test, misses included). Reports already in `reports/` open instantly; any other race is built on request and cached in `.app-cache/`. A synthetic demo race works offline.

**Free hosting.** On [Streamlit Community Cloud](https://streamlit.io/cloud), sign in with GitHub, choose this repository and `streamlit_app.py`, and deploy; `requirements.txt` installs everything. The app sleeps after about 12 hours without visitors, and the first visit after that takes a short while to wake it.

---

## Headline results: 2025 Italian Grand Prix (Monza)

| Finding | Result |
|---|---|
| Best plan, modelled | One stop, medium then hard, pitting around lap 24 |
| Most common plan, actual | Medium then hard (11 of 19 drivers) |
| Pit window | Any lap from 15 to 38 costs under 2 s against the optimum. Real medium-to-hard stops fell between laps 18 and 38 |
| Tyre wear | Low: medium +0.027 ±0.002 s/lap, hard +0.016 ±0.001 s/lap. Medium about 0.18 s faster than hard on fresh tyres |
| Pit stop cost | About 24.6 s under green flag |

**What this means:** Monza was a low-wear, one-stop race. The flat pit window meant timing cost almost nothing, so teams could time the stop around traffic and track position rather than tyre life.

**The McLaren pit-stop swap, seen in the data.** On lap 44, Piastri ran 3.7 s behind Norris. McLaren pitted Piastri first on lap 45 and Norris on lap 46, and a slow stop dropped Norris to 2.1 s *behind* his teammate. That is a 5.8 s swing in one stop exchange. The lap-by-lap positions then show the two cars swapping back on lap 49, when McLaren ordered Piastri to return the place. It is a good reminder that strategy models describe the time cost of a decision, while execution and team policy decide the outcome.

## Does the model match reality? Seven 2025 races

`python -m f1strategy.validate --year 2025` back-tests the model against what teams actually ran ([full table](reports/validation-2025.md)).

| Race | Most common plan raced | Model's best plan | Match |
|---|---|---|---|
| Bahrain | Soft-Medium-Hard (two stops) | Two stops | Stops match |
| Japan | Medium-Hard | One stop, Medium-Hard | Yes |
| Spain | Soft-Medium-Soft-Soft | Two stops, Soft-Soft-Medium | No: see below |
| Britain (wet) | Inter-Inter-Medium | Not modelled: 74% of laps on wet tyres | n/a |
| Hungary | Medium-Hard | Two stops, Medium-Hard-Hard | No: see below |
| Italy | Medium-Hard | One stop, Medium-Hard | Yes |
| Abu Dhabi | Medium-Hard | One stop, Medium-Hard | Yes |

**What the misses teach.** The two misses are the most useful rows, because both are things a pure tyre model cannot see:

- **Spain:** a two-stop was the expected plan, but a late safety car let almost the whole field take a cheap extra stop for fresh softs. The model prices pit stops at their green-flag cost and doesn't plan for safety cars.
- **Hungary:** the model's two-stop matched McLaren's own pre-race view, which was a two-stop baseline. Norris won on a one-stop by keeping track position at a circuit where overtaking is hard. The model optimises time, not position.

In revenue terms, it's the difference between a pricing model and the market: the model gives the best price on paper, and events and competitor behaviour decide what actually happens.

## Predicting the strategy before the race

```bash
python -m f1strategy --year 2026 --gp "Abu Dhabi" --pre-race
```

Before a race there are no race laps to fit, so the prediction needs two other sources:

1. **Season so far.** The median tyre wear and pace of each compound across the season's completed races.
2. **This weekend's practice.** Teams rehearse the race on Friday with long runs on one set of tyres. The tool finds those runs and measures how fast lap times rise with tyre age. Practice laps also get quicker as fuel burns off and the track rubbers in, so the practice figure is corrected by how far practice and race wear differed at earlier races.

Pit stop cost and race distance come from last year's race at the same circuit.

**Does practice help? I tested it, and it didn't.** `python -m f1strategy.validate --year 2026 --pre-race` predicts each 2026 race before it was run, using only races held earlier ([full table](reports/prerace-validation-2026.md)):

| Pre-race method, 22 races in 2026 | Exact plan (stops and compounds) | Right number of stops |
|---|---|---|
| **Season medians (the default)** | **8** | 12 |
| 50/50 blend of season medians and practice | 5 | 12 |
| Always one stop, medium then hard | 7 | 11 |

Practice long runs are short and noisy, and they kept making the soft tyre look more durable than it was. So the default uses the season medians, and the report shows practice only as a cross-check. An earlier check had used races from *after* each prediction, which flattered practice; it was the strict "earlier races only" test that showed it didn't help. That is the same discipline as checking a new forecast against the historical booking curve before trusting it.

**Abu Dhabi 2026, predicted on 5 December 2026, the day before the race:** one stop, medium then hard, pitting around lap 26, with any lap from 21 to 37 within 2 s. Practice agrees, with the soft at 0.041 against a season median of 0.049 s/lap and the medium at 0.067 against 0.064. There were too few hard-tyre long runs to check that compound ([report](reports/2026-abu-dhabi-grand-prix-prerace/README.md)).

![Pre-race wear chart](docs/img/prerace_wear.png)

## Predicting qualifying, sector by sector

```bash
python -m f1strategy --year 2026 --gp "Abu Dhabi" --quali
```

For each of the three timed sectors, the estimator predicts every driver's gap to the fastest car from two sources:

1. **Practice push laps.** Each driver's best valid sector times on soft tyres this weekend (plus sprint qualifying on sprint weekends).
2. **This season's qualifying, in sectors with a similar layout.** Every sector on the calendar gets a profile: its share of straights and of low-, medium- and high-speed corners, taken from curated circuit sections and one lap of telemetry. Abu Dhabi's first sector (83% straight) is closest to Austria's first sector, for example. A driver's history is their qualifying gap in earlier sectors, weighted towards similar layouts and recent races.

The two are blended 50/50, sector by sector, and summed into a predicted lap.

**Back-test, 21 dry qualifying sessions in 2026,** each predicted from its own practice and earlier rounds only ([full table](reports/quali-validation-2026.md)):

| Method | Poles right | Avg. position error | Rank correlation | Q3 drivers right (of 10) |
|---|---|---|---|---|
| Practice only | 4 | 2.45 | 0.84 | 8.6 |
| History, similar sectors | 5 | 2.23 | 0.88 | 8.7 |
| History, all sectors equally | 5 | 2.20 | 0.88 | 8.7 |
| **Blend: practice + similar sectors (default)** | **7** | **2.08** | 0.88 | **8.9** |
| Blend: practice + all sectors | 6 | 2.07 | 0.88 | 8.9 |

Blending practice with history clearly beats either alone. Matching sectors by layout, though, did **not** measurably beat weighting every sector equally: one extra pole in 21 is noise. I kept it as the default because it shows *where* each driver is expected to gain or lose time, not because it predicts better.

**Abu Dhabi 2026, predicted on 5 December 2026 before qualifying:** Norris on pole, 0.04 s ahead of Verstappen, with Russell third and the top seven covered by 0.17 s. Practice favours McLaren (Norris fastest in practice) while this season's history favours Mercedes (Russell and Antonelli first and second). The predicted fastest sectors are Russell in sector 1, Antonelli in sector 2 and Norris in sector 3 ([report](reports/2026-abu-dhabi-grand-prix-quali/README.md)).

![Predicted qualifying chart](docs/img/quali.png)

## What it does

| Question | Method | Output |
|---|---|---|
| How fast does each tyre wear? | Compare every car **on the same lap**, so fuel burn, track grip and wind cancel out. A regression with driver and lap effects then isolates tyre age per compound | Seconds lost per lap of tyre age, plus raw pace gap between compounds |
| What does a pit stop cost? | In-lap + out-lap minus two typical laps, green-flag stops only | Median pit-lane loss (s) |
| Did the undercut work? | Every stop made from within 3.5 s of the car ahead, scored once both cars have stopped | Time gained or lost per battle |
| What was the optimal plan? | Enumerates every legal one-stop and two-stop plan using the fitted model | Best compound mix, pit laps and the cost of getting it wrong |
| What's the best plan **before** the race? | Season-median tyre model from earlier races, with teams' Friday race-simulation runs as a cross-check, back-tested against what teams raced | A predicted plan and pit window, before a single race lap is run |
| Who will be fastest in qualifying? | Practice push laps blended with this season's qualifying pace in sectors of similar layout, back-tested on 2026 | Predicted order, gap per sector, and which tracks each sector resembles |
| How sure are we? | Every wear rate gets a **margin of error** (standard error). Tyres are only used if it is tight, under ±0.015 s/lap, and with enough laps. The plan is then re-checked with wear at 60% to 150% of the measured rate | Whether the call survives model error |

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
| Margin of error on each wear rate | Not trusting a forecast built on a handful of bookings |
| Testing whether Friday practice improves on the season average (it didn't) | Testing whether this week's booking pickup improves on the historical booking curve before relying on it |

The skills carry straight over: cleaning noisy operational data, fitting a model you can explain, optimising a decision, and being honest about what the data can't tell you.

## Data sources

- **TracingInsights (default, free, no login).** Per-lap timing published as open JSON at [github.com/TracingInsights](https://github.com/TracingInsights) under the Apache-2.0 licence, derived from the official F1 timing feed. Files are cached in `.ti-cache/` after the first download.
- **FastF1 (optional).** `--source fastf1`. Since 2026, Formula 1's timing archive requires an F1TV account, which needs FastF1 3.9+ (Python 3.10+) and a login.
- **Synthetic demo.** `--demo` generates a race with known tyre parameters, used by the tests to check the model recovers the truth. `synthetic.make_practice` does the same for practice sessions.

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
  practice.py         pre-race prediction: practice long runs, calibration, blend
  quali.py            qualifying estimator: push laps, sector layout profiles, similar-sector history
  validate.py         back-test the model (and pre-race predictions) against what teams ran
  app.py              Streamlit app (run with: streamlit run streamlit_app.py)
  app_data.py         the app's data layer: saved reports, what-if re-runs, on-demand builds
  synthetic.py        synthetic race with known ground truth (tests and demo)
reports/              generated race reports
tests/                pytest suite, runs offline
```

## Assumptions and limits

- Tyre wear is modelled as **linear** in tyre age. Real tyres can fall off a cliff late in a stint (visible for the medium at Monza after about 30 laps), so the optimiser can favour stints longer than a real team would run.
- Because wear is linear, the **order of stints does not change total time** (medium then hard = hard then medium). Real teams also weigh track position, tyre warm-up and safety-car risk.
- A compound needs at least **60 laps across 4 stints**, and a wear-rate margin of error under ±0.015 s/lap, to be used by the optimiser. Wear is measured through pit stops (a car's pace change when its tyres reset, relative to the field), so races with few stops in dry conditions may not be modelled at all. Wet races are reported without a model.
- Pace gaps between compounds can absorb conditions the model doesn't track, such as track temperature when a compound is mostly used early or late in the race.
- The optimiser prices stops at their green-flag cost and ignores **safety cars** and **track position**, the two reasons behind the Spain and Hungary misses above.
- A negative measured wear rate means wear was too small to detect; the optimiser treats it as zero.
- Laps under safety car, VSC or yellow flags, plus lap 1, in- and out-laps, and laps slower than 107% of a driver's median, are excluded from the tyre model.
- **Pre-race predictions** use season medians of tyre wear by default, because they beat a blend with practice in the 2026 back-test. The rule that ignores negative practice wear was added after that back-test first ran, so the blend's score is not fully out of sample.
- Practice long runs are race-simulation runs of 6+ laps within 2.5% of the stint median. A compound needs 20 laps over 3 runs for a practice figure.
- A practice slope is not race wear: fuel burn, track rubbering in and engine modes all change lap times during a run. It is corrected by one number, the median gap between race wear and practice slope over earlier races. That single correction is the same for every track and compound.
- Pre-race pace gaps between compounds are **season medians**, not measured at the track, because teams' practice fuel loads are unknown. Compound names (soft, medium, hard) map to different Pirelli compounds at each track, so season medians mix them.
- Pre-race pit stop cost and race distance come from **last year's race at the same circuit** (matched by circuit, so renamed events still match). A new venue uses a 22 s default and needs `--laps`.
- The **qualifying estimator** uses each driver's best valid sector times on soft tyres. Teams run different fuel loads and engine modes in practice, so practice gaps can understate or overstate true pace.
- Sector layout profiles rely on TracingInsights' curated circuit sections; Las Vegas, Madrid and (in this data) Bahrain have none, so their sectors count only when every sector is weighted equally. History settings are fixed rather than tuned: similarity to the power 4, a six-race half-life, and sector gaps capped at 3% (a bigger gap is an incident, not pace). The 50/50 default was chosen after seeing the back-test.
- Drivers with little qualifying history this season use their team's history. The estimator predicts the qualifying result, not the starting grid: grid penalties and slipstreaming in qualifying are not modelled.
- The undercut test uses a 3.5 s gap threshold, so battles just outside it are not scored. The Monza McLaren exchange began at 3.7 s and is described above rather than in the automatic table.

## Running the tests

```bash
pip install --prefer-binary -e ".[dev]"
pytest -q
```

The 16 tests check that the model recovers known tyre parameters from synthetic races, including when the whole track speeds up. They also check that thin compounds are excluded, that a wet race produces a report instead of crashing, that the undercut logic is right on hand-built cases, and that the data loaders parse correctly. CI runs them on every push.

This project is unofficial and not associated with the Formula 1 companies.
