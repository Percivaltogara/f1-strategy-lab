# Italian Grand Prix 2025: strategy report
_Source: TracingInsights (F1 timing data). 53 laps, 897 representative dry laps._

## Key findings

- **Model's optimal plan:** 1-stop on M + H, stints of 24/29 laps (pit on lap 24). Most common plan actually raced: M-H (11 drivers).
- **Pit stop cost:** about 24.6 s under green flag, from 19 stops.
- **Pit window:** pitting anywhere from lap 15 to 38 costs under 2 s against the optimum, so teams had freedom to time the stop around traffic.
- **Fastest-wearing compound:** Medium at 0.027 s per lap of tyre age.
- **Not modelled:** Soft had too little running to estimate reliably, so the optimiser does not use it.
- **Undercut:** 1 green-flag attempt, 0% succeeded, median gain -4.90 s.
- **Sensitivity:** the optimal plan holds from 60% to 150% of measured wear, so the call is robust.

## Strategies raced

![Strategies](strategy.png)

## Tyre degradation

![Degradation](degradation.png)

| compound | deg_s_per_lap | deg_se | offset_s | n_laps | n_stints | usable |
|---|---|---|---|---|---|---|
| SOFT | nan | nan | nan | 20 | 3 | no: too little running (under 60 laps / 4 stints) |
| MEDIUM | 0.027 | 0.0019 | -0.182 | 389 | 15 | yes |
| HARD | 0.0159 | 0.0013 | 0.0 | 460 | 16 | yes |

_deg_s_per_lap: seconds lost per lap of tyre age, comparing cars on the same lap. offset_s: raw pace vs the reference compound on fresh tyres (negative = faster). Negative wear rates mean wear was too small to detect; the optimiser treats them as 0._

## Pit window

![Pit window](pit_window.png)

| Stops | Mix | Plan | PitLaps | Stints | DeltaS |
|---|---|---|---|---|---|
| 1 | M+H | M-H | (24,) | 24/29 | 0.0 |
| 2 | M+H | M-M-H | (17, 34) | 17/17/19 | 19.06 |

### What if the tyres wear faster or slower?

| DegScale | BestStops | BestMix | Stints | TwoStopMinusOneStopS |
|---|---|---|---|---|
| 0.6 | 1 | M+H | 27/26 | 20.44 |
| 0.8 | 1 | M+H | 25/28 | 19.76 |
| 1.0 | 1 | M+H | 24/29 | 19.06 |
| 1.2 | 1 | M+H | 23/30 | 18.33 |
| 1.5 | 1 | M+H | 22/31 | 17.24 |

## Undercut battles

![Undercuts](undercuts.png)

| Attacker | Defender | AttackerPitLap | DefenderPitLap | LapsDelay | GapBefore | GapAfter | GainedS | Result | Neutralised |
|---|---|---|---|---|---|---|---|---|---|
| STR | OCO | 49 | 51 | 2 | 2.266 | 7.166 | -4.9 | Overcut held | False |
