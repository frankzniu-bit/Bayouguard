# BayouGuard forecast service

Serves our 6-hour flood forecast for 17 bayou sensors at `/latest.json`. The app reads it through `SECOND_OPINION_URL`.
It reads public USGS water levels and airport rain. It has no passwords or keys and takes no user data.

The Python files are copies. Do not edit them here: change them in `backtest/`, then run `python release.py <this folder>`.

- A visit gets the last forecast at once and starts a new one in the background if that is over 20 minutes old.
- Render's free plan sleeps after 15 minutes without a visit, so a free timer (cron-job.org) opens `/health` every 10 minutes.
- Each forecast expires after 2 hours. If this service stops, the app goes back to the backend's result by itself.
- `/health` shows when the last forecast was made.

Turn it off: remove `SECOND_OPINION_URL` from the app and redeploy it, or suspend this service in Render.
