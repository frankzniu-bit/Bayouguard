# Storm replay race: rules for every entry

**Goal.** Predict bayou levels 1, 3 and 6 hours ahead and the chance a sensor
reaches its NWS action stage within 6 hours, better than "it keeps rising at
this rate". The winner becomes BayouGuard's replay-and-improve loop.

**Data.** `replay.load("dev")` gives 2015-2023 only. `history` holds 15-minute
levels (17 targets, 13 helper sensors), hourly airport rain, and site info.
`history.ahead` (day-ahead rain forecasts) is empty before 2024; don't use it. `rows` are the moments to
predict. Calm hours are sampled 1 in 40 and carry `weight` 40. Read
`replay.py` first; it is short.

**Off limits.** `data/raw`, `data/final`, anything from 2024 on, any download,
installing packages, and editing files outside your own folder. 2024-2026 is
scored once, by the organizer. Looking at it disqualifies the entry.

**Git.** Run no git commands. Another session is using this repository.

**Your folder.** `entries/<name>/`: `entry.py` (class `Entry`, fit/predict) and
`NOTES.md` (what you tried with its score, what failed, at most 40 lines).
Helper modules must have a unique name starting with `<name>_`.

**Score.** `.venv/bin/python race.py <name>` runs 5 folds; each year is predicted
by a model that never saw it, and the referee re-predicts sample rows with the
future deleted. Any difference fails the entry. `--quick` skips that check while
you experiment; the final run must not use it.
- Primary: `AP` (average precision of flood warnings, 0-1, higher is better).
- Also reported: share of floods caught, caught with 3+ hours' notice, and
  level error in feet.

**Selection: best-of.** Highest AP on the unseen 2024-2026 storms. If two are
within the noise (90% interval of the difference includes 0), the simpler wins.

**Honesty.** Choose settings with inner splits of the training folds, or say in
NOTES.md that you tuned on the reported score and how many variants you tried.
Per-sensor constants (e.g. a normal level) must be learned in `fit`, not from
the rows being predicted.

**Machine.** Shared by several workers: at most 2 threads (`OMP_NUM_THREADS=2`,
`n_jobs=2`), under 4 GB of memory, and a full race under 4 minutes. Stop after
about 45 minutes of work or 12 scored variants, whichever is first.

**Starting point.** 157,492 rows, 164 floods in 39 separate weeks, most of them in
2015-2019. Baselines: stays_same AP 0.098 (catches 21%), keeps_rising AP 0.102.
Few floods and strong storm-to-storm differences: beware of overfitting.
