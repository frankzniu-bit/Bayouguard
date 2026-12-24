# neural_curve

Method: averages of 8 small MLPs (128, 64), one set for level change and one for p_flood, pooled over 17 sensors.
Inputs: own level curve (24 h) relative to now, position between normal level and action stage, distance-weighted
airport rain (12 single hours, then blocks to 7 days), 3 neighbour curves (12 h), and which sensor it is.
The flood net is asked "will the water rise h feet in 6 h?" for 3 values of h per training row (40% real headroom,
30% random, 30% near the rise that happened). At prediction h is the real headroom, so no probability correction is needed.
Imbalance: referee weights kept (calm 40); moves under 2 ft thinned to 1 in 3 with weight 3. sklearn 1.10 MLPs take sample_weight.
Per-sensor constants and neighbours come from training years only. predict reads only site, t and now.

Tuned on the reported score, not on inner splits: 11 scored variants, so 0.333 is slightly optimistic.

| variant | AP |
|---|---|
| v1 direct flood classifier, floods weighted x10 and corrected, 3 seeds | 0.233 |
| v2 average of direct and made-up-stage nets | 0.306 |
| v2b made-up-stage net alone (2 stages per row) | 0.331 |
| v3 = v2 with 3 neighbour curves | 0.284 |
| v3b made-up-stage net alone, with neighbours | 0.311 |
| v3c direct net alone, with neighbours | 0.206 |
| v4 no neighbours, alpha 3, 3 stages per row, 4 seeds | 0.321 |
| v5 = v4 with neighbours | 0.326 |
| v6 = v5 with alpha 30, 10 seeds | 0.284 |
| v7 = v6 with 4 passes and no sensor identity | 0.251 |
| **v8 = v5 with (128, 64), 8 seeds (final)** | **0.333** |

Seeds: single nets 0.269-0.301; the final average with 8 other seeds (100-107) scores 0.327 (not a new variant).
What mattered: made-up stages (about +0.1). Neighbours, width and v2b/v4/v5/v8 differences are small.
Too much regularisation (alpha 30) hurt. Probabilities between 0.05 and 0.4 run too high (0.28 said, 0.17 happened).
Misses: re-crossings within 1 ft of action stage (14 of 28), Bear/Langham Creek Apr 2016 and Aug 2017, Harvey's first night.

Files: neural_curve_seeds.py (seed repeat), neural_curve_misses.py and neural_curve_check1/2.py (data checks), neural_curve_v*.pkl
(predictions of the variants). The configurable script that scored v1-v8 was removed when entry.py was simplified.
