# BayouGuard forecast service

Serves our 6-hour flood forecast for 17 bayou sensors at `/latest.json`. The app reads it through `SECOND_OPINION_URL`.
It reads public USGS water levels and airport rain. It has no passwords or keys and takes no user data.

The Python files are copies. Do not edit them here: change them in `backtest/`, then run `python release.py <this folder>`.

- A visit gets the last forecast at once and starts a new one in the background if that is over 20 minutes old.
- Render's free plan sleeps after 15 minutes without a visit, so a free timer (cron-job.org) opens `/health` every 10 minutes.
- Below action stage a sensor is `likely` (a chance of 50% or more: the app says "do not drive"), `possible` (from the model's own
  cutoff, about 36%: the app says "caution") or `calm`.
- Once `likely`, a sensor below action stage stays `likely` until its chance falls below that same cutoff, or for 6 hours after its
  last chance of 50% or more. So `likely` can come with a `p_flood` between 0.36 and 0.50.
- Once water is over action stage, a sensor stays `likely` until 6 hours after our last `likely` prediction there. After that it is
  `flooding`. This is worked out from recent readings each time, so a restart changes nothing. While held, `p_flood` is null.
- Each forecast expires after 2 hours. If this service stops, the app goes back to the backend's result by itself.
- `/health` shows when the last forecast was made.

Turn it off: remove `SECOND_OPINION_URL` from the app and redeploy it, or suspend this service in Render.
