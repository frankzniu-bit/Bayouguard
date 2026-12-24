# upstream: use the bayou network

Method: per sensor, one ridge regression predicts the rise over 1/3/6 h from its own recent rises, yesterday's tide,
upstream gauges' heights, rises and "water already past the upstream gauge", and airport rain. Travel time = the lag (0-12 h) at which
hourly rises match best, learned in fit on training years. One logistic regression shared by all sensors turns room to
action stage, forecast rises, upstream rises and rain into p_flood. It trains on level forecasts made for unseen years.
Six sensors have no usable upstream gauge and use nearest gauges instead (NEIGHBORS).

Scored variants (12, all on the reported 2015-2023 folds; upstream_tries.jsonl). AP, then share caught with 3+ h:
- all_both (ridge 30, logistic 10, average with trees)  0.339  0.305
- no_network 0.313 | no_rain 0.336 | no_rain_no_network 0.289 (same settings as all_both)
- logit only 0.339 | trees only 0.247 (trees overfit the few floods)
- **final** (logistic only, ridge 1000, logistic 300)   0.343  0.293
- final_no_network 0.331  0.220
- final_no_upstream (neighbors kept) 0.319  0.207
- final_no_rain 0.329  0.329
- final_no_rain_no_network 0.287  0.238
- final_other_bayous (upstream lists swapped for close gauges on other bayous) 0.330  0.238

Upstream helps, 90% interval of the AP gain: +0.013 [0.001, 0.022] over no network; on the 11 sensors with an upstream
gauge +0.025 [0.010, 0.039]. Other-bayou gauges give nothing, so the gain is not only shared rain.

How settings were chosen: dropping trees came from the reported score. Ridge and logistic strength came from inner year
splits of the training folds (upstream_inner.py), about 28 options, averaged over the five folds, so not fully nested:
each fold's test years sit in other folds' training. Base 0.314, chosen 0.336.
Failed on inner splits (no gain over noise): peak-of-6-h target, shortfall/speed ratio, height x rise terms, county-wide
rise, per-sensor offsets. That option code was removed from entry.py, so upstream_inner.py now runs only alpha,
logit_alpha and the use_* switches.

Weak spots: Langham (1 of 6 caught), Bear (3/7), Cypress at Grant (8/14, 2016) and Katy-Hockley (12/21).
Several learned travel times are 0 min: there the same rain, not travelling water, sets the timing.
