# past_storms: nearest past moments

Each moment becomes 19 numbers (room to action stage, height above the gauge's trailing 30-day low level,
rises over 0.5-24 h, upstream and area-wide rises, nearby rain over 1 h to 30 days), scaled by a typical big
rise at that gauge. The 40 nearest training moments are kept, at most 3 per storm week, other gauges penalised.
p_flood = weighted share whose 6 h peak rise would have used up the room left here. Levels = weighted median
rise, moved halfway by a ridge correction for not being identical. `explain()` lists the top matches.

## Honesty
TUNED ON THE REPORTED SCORE: 7 scored variants, the best AP kept, so 0.313 is somewhat optimistic.
Feature weights, cap, keep and blur were set by hand before the first score; no later variant beat them.
The final entry is v1 plus the half correction on levels only (chosen from v2/v6 level errors); same AP as v1.
Scale, means and correction slopes are learned in `fit` from training rows. `weight` is used in `fit` only.

## Scored variants (AP, 3 h error in feet)
| variant | AP | err3 |
|---|---|---|
| v1 hand weights, 3 per week, 40 matches | 0.313 | 0.710 |
| v2 v1 + full linear correction on p_flood and levels | 0.271 | 0.693 |
| v3 v1 with 1 match per week | 0.297 | 0.718 |
| v4 learned weights, storm-size scale, 60 matches | 0.293 | 0.726 |
| v5 hand weights, storm-size scale | 0.286 | 0.713 |
| v6 v4 + half correction on p_flood and levels | 0.284 | 0.684 |
| v7 v1 with 100 matches | 0.299 | 0.727 |

v1 minus v4: +0.019, 90% interval -0.001 to +0.047 (a tie). v1 minus v5: +0.026, 0.008 to 0.041.
v4's weights were learned inside `fit` (leave-week-out log loss). Eight learning settings were compared on that
inner loss for two folds; training cut it 7-11%, but AP did not improve, so the learning code was removed.

## Weak spots
- Little notice: 88% caught, 24% with 3+ hours. Median p_flood is 0.65 one hour before, 0.07 three hours before.
- Overconfident between 0.1 and 0.5 (says 0.35, happens 0.16).
- Misses first bursts from low water: Whiteoak 2015/2017/2019, Bear and Langham Creek, Brays 2015/2017.
- Matches can come from years after the replayed storm; the live app would only have earlier ones.
- Datum shift of 2016-10-01 and the missing rain years are left as they are, by the organizer's instruction.
