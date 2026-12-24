# simple_rules: a flood forecast that fits on one page (no machine-learning model)

Final race score: AP 0.352 (keeps_rising 0.102), 88% of 164 floods caught, 32% with 3+ h notice,
level error 0.24 / 0.80 / 1.57 ft at 1 / 3 / 6 h. Future-leak check passed.

## The formula: 10 fitted constants, shared by all 17 sensors (values from all of 2015-2023)
Look up five numbers:
- room = action stage - level now (ft)
- rate = 4 x (level now - level 15 min ago); up_rate = same, fastest-rising upstream gauge (ft/h)
- rain1, rain48 = inches in the last 1 h and 48 h at whichever of the 7 airports had the most
- waiting = (highest upstream gauge above its usual level) - (this sensor above its usual level), ft
  "usual level" = median of the last 30 days. No gauge upstream: up_rate = waiting = 0.

score = -5.99 - 1.40 ln(room + 0.1) + 2.65 ln(1 + (rate + up_rate, at least 0) / (room + 0.1))
        + 2.76 sqrt(rain1) + 1.04 sqrt(rain48) + 0.148 waiting
chance of action stage within 6 h = 1 / (1 + e^-score)

level in h hours = now + max(rate,0) x F + [min(rate,0) + 0.370 rain1 + 0.159 max(waiting,0)] x S
        F = 0.53 (1 - e^(-h/0.53)),  S = 4.34 (1 - e^(-h/4.34))
Not fitted by the optimiser but picked by comparison: 15 min, 1 h, 48 h, 30 days, 0.1 ft, the square roots
and logs. The upstream list is a hand-made map. Constants move little between folds.

## How settings were chosen
Inner splits only (simple_rules_explore.py: each race fold's training years, split again). About 230 formulas
compared that way, which is many, and together they saw every year, so 0.352 may be slightly flattering.
At the time of choice the 0.1 ft version was best in all 5 folds' training years.
Scored variants: 3. (1) 0.5 ft offset 0.340. (2) 0.1 ft offset 0.349. (3) rolling usual level 0.352.

## What failed or did not earn a constant (inner AP, against the version of that moment)
- Dropping from 0.349: fill rate 0.271, rain1 0.319, rain48 0.325, both upstream inputs 0.326, waiting 0.336.
- Rain averaged near the sensor only: 0.270; adding the rainiest airport: 0.288, and the average became useless.
- One "water coming / room left" ratio instead of a sum: 0.237 vs 0.260.
- Subtracting the coming rise from the room: 0.19-0.29 vs 0.300. Per-sensor constants: 0.288-0.301 vs 0.300.
- Acceleration, season, hour, citywide rise, nearby gauges, 6 h and 7-day rain: no gain (within 0.005) or worse.

## Still misses
Storm onset: 3+ h before the crossing, usually no rain or rise is visible yet. Cypress at Grant (6 of 14),
Bear, Langham (4 of 6), Harvey's start, and levels hovering just under action stage.
Data warning: 6 gauges change zero on 2016-10-01 05:00 UTC, two of them targets (Sims, Greens at Ley).
