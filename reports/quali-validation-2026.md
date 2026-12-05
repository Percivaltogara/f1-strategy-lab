# Qualifying estimator vs reality, 2026

Each dry qualifying session predicted from that weekend's practice (and sprint qualifying) and earlier rounds only.

PoleRight: sessions where the predicted pole sitter took pole. MeanPosError: average places between predicted and actual position. RankCorr: rank correlation of the two orders (1 = identical). Top10Overlap: drivers correctly predicted to reach Q3, out of 10.

| Method | Sessions | PoleRight | MeanPosError | RankCorr | Top10Overlap |
|---|---|---|---|---|---|
| Practice only | 21 | 4 | 2.45 | 0.84 | 8.57 |
| Similar-sector history | 21 | 5 | 2.23 | 0.88 | 8.71 |
| All-sector history | 21 | 5 | 2.2 | 0.88 | 8.67 |
| Blend: practice + similar sectors | 21 | 7 | 2.08 | 0.88 | 8.86 |
| Blend: practice + all sectors | 21 | 6 | 2.07 | 0.88 | 8.86 |

## Per session (practice + similar sectors)

| Round | Race | Predicted pole | Actual pole | PoleRight | MeanPosError | RankCorr | Top10Overlap |
|---|---|---|---|---|---|---|---|
| 1 | Australian GP | HAM | RUS | False | 2.6 | 0.72 | 9 |
| 8 | Austrian GP | ANT | RUS | False | 1.45 | 0.95 | 10 |
| 15 | Azerbaijan GP | RUS | RUS | True | 3.45 | 0.72 | 7 |
| 16 | Bahrain GP | RUS | VER | False | 2.73 | 0.86 | 9 |
| 7 | Barcelona GP | RUS | RUS | True | 1.36 | 0.94 | 9 |
| 10 | Belgian GP | ANT | ANT | True | 1.55 | 0.95 | 9 |
| 9 | British GP | ANT | ANT | True | 1.27 | 0.96 | 10 |
| 5 | Canadian GP | RUS | RUS | True | 2.82 | 0.81 | 9 |
| 2 | Chinese GP | RUS | ANT | False | 1.91 | 0.93 | 9 |
| 12 | Dutch GP | LEC | NOR | False | 2.55 | 0.89 | 7 |
| 11 | Hungarian GP | ANT | NOR | False | 1.36 | 0.97 | 9 |
| 13 | Italian GP | ANT | GAS | False | 2.09 | 0.88 | 9 |
| 3 | Japanese GP | RUS | ANT | False | 1.73 | 0.91 | 8 |
| 21 | Las Vegas GP | RUS | ANT | False | 1.91 | 0.9 | 9 |
| 19 | Mexico City GP | LEC | HAM | False | 1.73 | 0.94 | 9 |
| 4 | Miami GP | ANT | ANT | True | 2.64 | 0.77 | 9 |
| 6 | Monaco GP | ANT | ANT | True | 2.82 | 0.81 | 8 |
| 22 | Qatar GP | VER | RUS | False | 1.36 | 0.96 | 10 |
| 17 | Singapore GP | RUS | VER | False | 1.9 | 0.92 | 9 |
| 14 | Spanish GP | ANT | NOR | False | 1.9 | 0.93 | 9 |
| 18 | United States GP | LEC | ANT | False | 2.45 | 0.75 | 9 |
