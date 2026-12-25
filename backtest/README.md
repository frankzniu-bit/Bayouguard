# BayouGuard storm loop

Predict, wait, grade, explain, improve. Runs on this computer only; the live app does not use it.

    .venv/bin/python loop.py record                       # run hourly during a storm
    .venv/bin/python loop.py grade                        # 6+ hours later
    .venv/bin/python loop.py storm 2024-07-08 2024-07-09  # why each flood was caught, late or missed
    .venv/bin/python loop.py audit                        # the same for every storm since 2015
    .venv/bin/python loop.py improve NAME                 # test a new idea in entries/NAME
    .venv/bin/python loop.py train 2026                   # train a new version
    .venv/bin/python loop.py approve VERSION              # a person makes it the champion

To replay a new storm, first run `fetch.py`, then `build.py`. In a new year, add it to `YEARS` in
`fetch.py` and to `FOLDS` in `replay.py`.

## What the explanations mean

- **rain we couldn't see**: a twin model told the rain that later fell warns at least an hour earlier. Better rain forecasts would help.
- **model**: even knowing the rain, the warning was late. Look here for new ideas.
- **sensor gap**: readings were missing before the flood.
- **barely crossed**: under 0.2 ft over action stage.

These are clues, not proof: the twin is a separately trained model with its own alert cutoff.

## Which model, and how sure we are

The champion is `boosted_all`: best score on the unseen 2024-2026 storms (AP 0.511; physics 0.443).
Two caveats. The rule set before the race would have picked `own_history_forest`, because the exam alone
could not separate the two; it was passed over afterwards because it is clearly worse across 2015-2023.
And across all years together `physics` leads (0.387 against 0.349), though it was tuned on most of those years.
The next storms should decide between `boosted_all` and `physics`.

## Shadow run: checking Genesis's live result

    .venv/bin/python shadow.py run      # hourly: compare, write shadow/latest.json, add to the log
    .venv/bin/python shadow.py grade    # 6+ hours later: who was right when they disagreed

| Genesis | Ours | Combined |
|---|---|---|
| anything | flood likely, or already at action stage | flood warning |
| HIGH | calm, flood chance under 5% | caution: high, not expected to flood within 6 hours |
| anything else | calm, or unavailable | Genesis's result, as now |

The app side is on the local branch `second-opinion` (`lib/secondOpinion.ts`, `lib/drive.ts`). It also needs every other source
to be known and quiet before it softens HIGH. On 2015-2026 storms, a flood still followed 1.1% of such hours with steady water
(2.9% without the 5% limit). The app ignores this file until `shadow.py` writes `"status": "live"`.

Ours never turns HIGH into safe and never softens CRITICAL. Users see none of this yet: the app does not
read `latest.json`. `hourly.plist` is its macOS schedule: replace
`/path/to` in it, then install it in `~/Library/LaunchAgents`. Stop it with
`launchctl bootout gui/$(id -u)/com.bayouguard.shadow` and delete that copy. Output goes to `data/hourly.log`. `run` also records for `loop.py grade`.

## Online service

`service.py` serves the champion's forecast over the web. `release.py FOLDER` copies it, and only what it needs, into the
`forecast-service/` folder of the `forecast-warnings` branch, which `render.yaml` deploys. Run it again after `loop.py approve`.
The app turns alerts on with `SECOND_OPINION_URL`; softening HIGH has its own switch, `forecastSoftensHigh`, which is off.
Render forgets its files on restart, so the log that `grade` reads still comes from the hourly job on this computer.

## Rain forecasts: the challenger

`rain_ahead` adds Open-Meteo's day-ahead rain forecast. Those were only archived from 2024, so it trains
on older storms with stand-in forecasts that were really issued before similar rain (`rain_ahead.py`).
On 2024-2026 it scored AP 0.53-0.56 against the champion's 0.51, and 0.47 when fed the wrong week's forecast.
With 24 floods that lead could still be luck, and those storms had been used before, so it is not the champion.
`record` logs both models and `grade` scores both. Perfect rain would score 0.76: that is the ceiling.

    .venv/bin/python rain_ahead.py 2023             # train it
    .venv/bin/python loop.py challenge VERSION      # record it next to the champion

## Weather Service forecasts: tested, not adopted

`fetch_nws.py` downloads the National Weather Service's airport rain forecasts (GFS MOS) for 2015-2026 and
`nws_rain.py` trains on them. One version, fixed before scoring, over all 173 floods, forecasts 6+ hours old:
AP 0.379 against the champion's 0.354, lead +0.024 (90% interval -0.004 to +0.048), 155 floods caught against 158.
That fails the rule below. The forecasts do carry information: the wrong week's drop the model to 0.269.
It is not wired into `record`.

## Rules

- Every past storm is judged by a model that never trained on that year.
- `improve` passes an idea only if its lead is clear of luck and it catches at least as many floods.
- Nothing becomes the champion until a person runs `approve`.
- 2024-2026 has been used as the final exam once. Later comparisons on it are no longer a fresh test;
  only storms that have not happened yet are.
