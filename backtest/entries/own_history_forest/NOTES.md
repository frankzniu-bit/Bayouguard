# own_history_forest

Random forests on one sensor's own past levels. No rain, no other sensors.
Final: 16 features measured from the action stage and from the sensor's normal level (median of the
training years), pooled over 17 sensors. 200-tree classifier for p_flood; 100-tree regressor for the
level change. predict() reads only site, t and now.

**Tuned on the reported score.** 8 variants scored, compared on the same 5 outer folds; no inner splits.
Choosing the variant on the other four folds each time gives AP 0.227, so 0.259 is somewhat optimistic
(part of that drop comes from mixing two models' probability scales in one ranking).

| variant | AP | caught | 3h+ |
|---|---|---|---|
| app_exact: BayouGuard's 7 inputs, raw feet, pooled | 0.092 | 0.012 | 0.000 |
| app_relative: same 7, levels measured from action stage | 0.211 | 0.640 | 0.067 |
| rich: 22 own-history features + hour, month | 0.263 | 0.848 | 0.177 |
| rich, min leaf 20 instead of 5 | 0.238 | 0.835 | 0.165 |
| rich, one forest per sensor | 0.192 | 0.402 | 0.122 |
| rich + made-up action stages as extra training | 0.238 | 0.817 | 0.134 |
| mean of rich and made-up stages | 0.262 | 0.848 | 0.189 |
| **lean: 16 features, no clock (final)** | 0.259 | 0.860 | 0.201 |

- lean was picked because it ties rich (rich minus lean 0.003, 90% interval -0.007 to 0.010) with fewer inputs.
- Level regressors were switched off while comparing, so err columns in tries.jsonl are "stays the same"
  for every variant except the first two. The final run has real level forecasts.
- app_exact uses my hyperparameters (300 trees, leaf 5) and Houston local time; the live model's are unknown here.
- Weakness: nearly half the floods (74 of 164) are first caught in the last hour. Of 74 floods that went
  3+ ft over action stage, 5% got 3+ hours' notice.
- `own_history_forest_try.py NAME '{json}'` reruns a variant; tries.jsonl is the log.
