"""Inputs a person can read off a gauge page and a rain table. Everything uses readings at or before t."""
import numpy as np
import pandas as pd

# The gauges whose water reaches each sensor next. Sensors with nothing gauged upstream get an empty list.
UPSTREAM = {
    "08068325": [], "08068720": [], "08072730": [], "08072760": [], "08073600": [], "08076997": [],
    "08068800": ["08068740", "08068780"], "08069000": ["08068900", "08068800", "08068325"],
    "08073700": ["08073600"], "08074000": ["08073700"],
    "08074500": ["08074020", "08074150", "08074250", "08074540"],
    "08074810": ["08074760", "08074800"], "08075000": ["08074810", "08074800"],
    "08075500": ["08075400"], "08075900": ["08075780"], "08076000": ["08075900"],
    "08076700": ["08076000", "08076500", "08076180"],
}
QUARTER = pd.Timedelta(minutes=15)
DAYS = 30


def reading(level, t, col):
    i = level.index.get_indexer(t)
    return np.where(i < 0, np.nan, level.values[i, col])


def rainiest(rain, t, hours):
    """Inches at whichever airport had the most over the last `hours` hours."""
    total = np.vstack([np.zeros(rain.shape[1]), rain.fillna(0).values.cumsum(0)])
    i = rain.index.get_indexer(t) + 1
    return (total[i] - total[np.maximum(i - hours, 0)]).max(axis=1).clip(0)


def usual_level(level, t):
    """Median hourly level over the 30 days up to t. Rolling, so it recovers when a gauge's zero is moved."""
    first, last = t.min() - pd.Timedelta(days=DAYS), t.max()
    hourly = level[first:last]
    hourly = hourly[hourly.index.minute == 0]
    return hourly.rolling(24 * DAYS, min_periods=24).median()


def features(history, rows):
    level, t = history.level, pd.DatetimeIndex(rows["t"])
    normal = usual_level(level, t)
    now, site = rows["now"].values, rows["site"].values
    own = level.columns.get_indexer(site)
    f = pd.DataFrame(index=rows.index)
    f["room"] = history.sites["action"].reindex(site).values.astype(float) - now
    f["rate"] = 4 * np.nan_to_num(now - reading(level, t - QUARTER, own))
    f["rain1"] = rainiest(history.rain, t, 1)
    f["rain48"] = rainiest(history.rain, t, 48)
    above_own = now - reading(normal, t, own)
    up_rate, waiting = np.zeros(len(rows)), np.zeros(len(rows))
    for s, gauges in UPSTREAM.items():
        m = site == s
        if not gauges or not m.any():
            continue
        cols = level.columns.get_indexer(gauges)
        a = np.column_stack([reading(level, t[m], c) for c in cols])
        b = np.column_stack([reading(level, t[m] - QUARTER, c) for c in cols])
        up_rate[m] = np.nanmax(np.nan_to_num(4 * (a - b)), axis=1)
        above = np.column_stack([reading(normal, t[m], c) for c in cols])
        gap = np.where(np.isnan(a - above), -np.inf, a - above).max(axis=1) - above_own[m]
        waiting[m] = np.where(np.isfinite(gap), gap, 0)
    f["up_rate"], f["waiting"] = up_rate, waiting
    return f
