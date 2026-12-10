# Abu Dhabi Grand Prix 2026: pre-race strategy prediction
_Source: TracingInsights (F1 timing data), practice sessions only. Calibrated on 19 earlier races._

## Key findings

- **Predicted best plan:** 1-stop on M + H, stints of 26/32 laps (pit on lap 26).
- **Next best:** 1-stop S-H, 2.7 s slower.
- **Pit window:** any lap from 21 to 37 costs under 2 s against the best lap.
- **Robustness:** at 150% of the predicted wear the best plan becomes a 2-stop on M+H.
- **Wear source:** season medians from 19 earlier races. In the back-test these beat a blend with practice, so practice is shown only as a cross-check.
- **Practice cross-check** (calibrated practice wear vs season median, s/lap): Soft 0.041 vs 0.049; Medium 0.067 vs 0.064.
- **Hard not measured in practice** (too few long runs).
- **Pit stop cost:** 21.4 s (2025 Abu Dhabi Grand Prix).

## Predicted tyre wear

![Predicted wear](wear.png)

| compound | long_runs | long_run_laps | practice_wear | practice_se | season_wear | predicted_wear | pace_vs_hard_s | source |
|---|---|---|---|---|---|---|---|---|
| SOFT | 17 | 152 | 0.041 | 0.01 | 0.049 | 0.049 | 0.1 | season median |
| MEDIUM | 10 | 75 | 0.067 | 0.018 | 0.064 | 0.064 | -0.21 | season median |
| HARD | 2 | 18 | - | - | 0.046 | 0.046 | 0.0 | season median (too few long runs) |

_practice_wear: the slope of lap time against tyre age in long runs, plus a calibration of -0.029 s/lap (the median gap between race wear and practice slope over earlier races). predicted_wear: 0% practice, 100% season median. pace_vs_hard_s: season median pace on fresh tyres vs the hard (negative = faster)._

### Long runs found (race simulations of 6+ laps)

| Session | SOFT | MEDIUM | HARD |
|---|---|---|---|
| Practice 1 | 4 | 6 | 0 |
| Practice 2 | 13 | 4 | 2 |

## Pit window

![Pit window](pit_window.png)

| Stops | Mix | Plan | PitLaps | Stints | DeltaS |
|---|---|---|---|---|---|
| 1 | M+H | M-H | (26,) | 26/32 | 0.0 |
| 1 | S+H | S-H | (27,) | 27/31 | 2.73 |
| 1 | S+M | S-M | (30,) | 30/28 | 4.48 |
| 2 | M+H | M-M-H | (18, 37) | 18/19/21 | 6.01 |
| 2 | S+M | S-M-M | (19, 38) | 19/19/20 | 8.64 |

### What if the tyres wear faster or slower?

| DegScale | BestStops | BestMix | Stints | TwoStopMinusOneStopS |
|---|---|---|---|---|
| 0.6 | 1 | M+H | 27/31 | 11.22 |
| 0.8 | 1 | M+H | 27/31 | 8.61 |
| 1.0 | 1 | M+H | 26/32 | 6.01 |
| 1.2 | 1 | M+H | 26/32 | 3.27 |
| 1.5 | 2 | M+H | 17/20/21 | -1.66 |

## What this does not know

- Grid positions, safety cars and team tactics (covering a rival's stop).
- Pace gaps between compounds are season medians, not measured at this track.
- Compound names map to different Pirelli compounds at each track, so season medians mix them.
