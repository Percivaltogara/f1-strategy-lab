# British Grand Prix 2025: strategy report
_Source: TracingInsights (F1 timing data). 52 laps, 128 representative dry laps._

## Key findings

- **No strategy model for this race:** 74% of laps were run on wet-weather tyres, so fewer than two dry compounds had enough clean running (at least 60 laps over 4 stints) to measure tyre wear. Most common plan actually raced: I-I-M (10 drivers).
- **Pit stop cost:** about 23.1 s under green flag, from 35 stops.
- **Undercut:** 2 green-flag attempts, 100% succeeded, median gain +15.28 s.

## Strategies raced

![Strategies](strategy.png)

## Dry running per compound

| compound | n_laps | n_stints | usable |
|---|---|---|---|
| SOFT | 24 | 3 | no: too little running (under 60 laps / 4 stints) |
| MEDIUM | 92 | 11 | no: only dry compound with enough running |
| HARD | 9 | 1 | no: too little running (under 60 laps / 4 stints) |

## Undercut battles

![Undercuts](undercuts.png)

| Attacker | Defender | AttackerPitLap | DefenderPitLap | LapsDelay | GapBefore | GapAfter | GainedS | Result | Neutralised |
|---|---|---|---|---|---|---|---|---|---|
| ALO | RUS | 37 | 38 | 1 | 1.291 | 5.346 | -4.055 | Overcut held | True |
| BEA | ALB | 41 | 42 | 1 | 0.779 | 3.236 | -2.457 | Overcut held | True |
| HAM | HUL | 41 | 42 | 1 | 2.488 | 7.855 | -5.367 | Overcut held | True |
| HUL | TSU | 9 | 11 | 2 | 1.104 | -13.898 | 15.002 | Undercut worked | False |
| STR | HUL | 6 | 9 | 3 | 1.167 | -20.995 | 22.162 | Undercut worked | True |
| STR | TSU | 10 | 11 | 1 | 0.952 | -14.611 | 15.563 | Undercut worked | False |
