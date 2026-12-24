# physics

One small water model per sensor, corrected by each reading. Final: AP 0.383, caught 87.2%, 3 h+ notice 31.7%,
errors 0.233 / 0.676 / 1.206 ft, leak check passed, 25 s. Per-sensor numbers: `physics_times.py`; misses: `physics_diag.py`.

**Method.** Depth above low water becomes flow-like q (power 2.3; q = 1 is action stage). Weighted airport rain times a
soil-wetness factor passes through two hillslope stores and a channel store, plus water arriving from upstream gauges.
Each hourly reading resets the channel store and nudges the hillslope stores (the last 15 minutes' rise too).
Future rain fades at a fitted rate. Then: the forecast peak, room left, regional rain, and "inches of rain in the next
2 hours that would cause a flood" go into a logistic regression with one offset per sensor. That turns past misses into odds.

**How settings were chosen.** Inner splits: 10 water-model fits, each skipping two year-groups, scored on training years.
About 100 inner comparisons, so the inner numbers are optimistic. They average over all five folds, so together they
touched every dev year. Only 2 different versions went through race.py: 0.370, then 0.383.
`active` and `weight` are used in fit only.

**Inner AP of what was tried** (noise is about 0.01)
- odds: forecast peak alone 0.257; log-rise error model 0.200-0.251; logistic 0.328; boosted trees on the same
  physical terms 0.287 against 0.337 for the logistic
- fewer terms helped: 13 terms 0.340, 7 terms 0.355, 6 terms plus sensor offsets 0.379
- depth power 1: 0.347, 5/3: 0.355, 2.3: 0.367, 3: 0.363 (lower power gives better raw levels)
- no upstream gauges 0.349 against 0.355; upstream trend carried 3 hours 0.382 against 0.379
- fit only big weeks (floor 0.3) 0.372; include small rises (0.03) 0.380 and better levels
- pulling sensors toward a shared median: 0.382 / 0.374 / 0.364 as the pull strengthens (not used)
- no gain: neighbours' rises (-0.005 to +0.002), rain within 20-40 km, 6 h rain, season, hour, soil memory 3 or 15 days,
  averaging depth powers (+0.001), odds trained on held-out states (-0.004); averaging year-blind models +0.002 (not used)

**Weak spots.** Langham Creek (5 of 6 floods missed), Bear Creek (3 of 7), Cypress at Grant (5 of 14; 4 of those topped action stage by under 0.1 ft).
West Belt's fitted drain time (182-659 h) is not physical: the model has no gauge upstream of it.
