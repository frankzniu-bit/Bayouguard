# boosted_all: boosted trees pooled over all sensors

About 50 inputs per sensor-hour: own level (gap to action stage, rates over 15 min to 24 h, hours left at this
rate), distance-weighted airport rain (1 h to 7 days), and all 30 sensors now (level and rise, each scaled by its own
history, plus the sensors upstream). Flood chance = 3 averaged classifiers with one-way (monotonic) constraints; levels
= one median regressor per horizon. Each training hour is used twice: once with the real action stage and once with a
made-up lower one, so ordinary storms also teach "will it pass this mark?".

`active` and `weight` are used in `fit` only. Per-sensor constants use training years only.

## Scored variants (10; settings were tuned on the reported score)
| variant | AP |
|---|---|
| v1 small trees (8 leaves), no made-up stages | 0.260 |
| v3 v1 without one-way constraints | 0.245 |
| v4 v1, calm weight 5 and flood weight 5 | 0.266 (Brier 1.10 vs 0.63) |
| v2 v1 + 2 made-up stages, weight 0.3, gap 1+ ft | 0.293 |
| v5 v2 + slow-river and fastest-rise inputs | 0.312 |
| v6 v5, made-up stages at full weight, gap 0.2+ ft | 0.315 |
| v7 v6 with 4 leaves | 0.283 |
| v8 v6 with 24 leaves, 300 trees | 0.350 (slow) |
| v9 48 leaves, 300 trees, 1 made-up stage | 0.339 |
| **v10 = v8 with 1 made-up stage + level models (final)** | **0.342** |

Nested check (settings picked on inner folds among v6, v7, v9, v10): AP 0.328, so tuning flatters 0.342 a little.
v8 vs v10 is within the noise; v10 was kept because it is faster.

## Removing inputs from the final model (extra runs, not used to choose)
no rain 0.333; no other sensors 0.337; own level only 0.284; no own level (and no made-up stages) 0.159.
Rain and other sensors stand in for each other: losing one is within the noise, losing both is not.

## Still missed
Flash rises that start from near-normal water, before the rain has fallen: Bear and Langham Creek (AP 0.10, 0.03),
Apr 2016, Aug 2016, 8 Aug 2017, start of Harvey. Also creeks receding or hovering inches below action stage (Cypress at Grant).
Only 21% of flood hours are flagged 3 h before the crossing.

Rerun: `boosted_all_lab.py` (variants), `boosted_all_nested.py`, `boosted_all_misses.py oof.pkl`, `boosted_all_checks.py`.
