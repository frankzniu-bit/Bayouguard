"""Turn data/raw into the replay's two parts:
  data/dev    2015-2023: what the entries may see
  data/final  2015-2026: scored once, on 2024-2026 only
"""
import sys
import numpy as np
import pandas as pd
from fetch import AIRPORTS, HELPERS, RAW, TARGETS, YEARS
from replay import DATA, HORIZONS

STAGES = {  # NWS (name, lat, lng, action, minor), from api.water.noaa.gov, 2026-12-21
    "08068325": ("Willow Creek near Tomball", 30.105, -95.546, 126.4, 129.4),
    "08068720": ("Cypress Creek at Katy-Hockley Rd", 29.950, -95.808, 154.3, 157.3),
    "08068800": ("Cypress Creek at Grant Rd", 29.973, -95.598, 119, 122),
    "08069000": ("Cypress Creek near Westfield", 30.035, -95.428, 82.5, 85.5),
    "08072730": ("Bear Creek near Barker", 29.830, -95.686, 108, 111),
    "08072760": ("Langham Creek at W Little York", 29.867, -95.646, 106, 109),
    "08073600": ("Buffalo Bayou at W Belt Dr", 29.762, -95.557, 59.2, 62.2),
    "08073700": ("Buffalo Bayou at Piney Point", 29.746, -95.523, 49, 52),
    "08074000": ("Buffalo Bayou at Houston", 29.760, -95.408, 17, 28),
    "08074500": ("Whiteoak Bayou at Houston", 29.775, -95.397, 29, 32),
    "08074810": ("Brays Bayou at Gessner Dr", 29.672, -95.528, 54, 57),
    "08075000": ("Brays Bayou at Houston", 29.697, -95.412, 38, 41),
    "08075500": ("Sims Bayou at Houston", 29.674, -95.289, 23.2, 26.2),
    "08075900": ("Greens Bayou near US 75", 29.956, -95.417, 81.8, 84.8),
    "08076000": ("Greens Bayou near Houston", 29.918, -95.306, 52, 55),
    "08076700": ("Greens Bayou at Ley Rd", 29.837, -95.233, 27, 30),
    "08076997": ("Clear Creek at Mykawa St", 29.596, -95.297, 40.5, 43.5),
}
# USGS moved these sensors' zero points. Earlier readings are shifted to today's
# zero, which is the one the flood stages use. (moment in UTC, feet to add before it)
ZERO_MOVES = {
    "08075500": ("2016-10-01 05:00", -4.55),
    "08076700": ("2016-10-01 05:00", -3.55),
    "08074020": ("2016-10-01 05:00", 26.84),
    "08074150": ("2016-10-01 05:15", -5.37),
    "08074250": ("2016-10-04 05:00", -5.69),
    "08074540": ("2016-10-01 05:00", -1.12),
    "08074800": ("2015-01-14 17:15", 1.01),
    "08075780": ("2026-07-16 16:30", 1.25),
}
CALM_WEIGHT = 40  # one calm hour in 40 is kept, standing for the rest


def read(kind, names, years):
    """A missing file stops the build: a silent gap once hid Harvey's rain."""
    return {n: pd.concat([pd.read_pickle(RAW / f"{kind}_{n}_{y}.pkl") for y in years]) for n in names}


def same_zero(site, s):
    if site in ZERO_MOVES:
        when, feet = ZERO_MOVES[site]
        s = s.copy()
        s[s.index < pd.Timestamp(when)] += feet
    return s


def clean(s):
    """15-minute grid, last reading at or before each mark, at most 45 minutes old."""
    s = s[~s.index.duplicated()].sort_index()
    # A lone reading 3+ ft away from both neighbours, which agree with each other, is a glitch.
    a, b = s - s.shift(), s - s.shift(-1)
    s = s[~((a.abs() > 3) & (b.abs() > 3) & (np.sign(a) == np.sign(b)))]
    return s


def rows_for(site, level, action, seed):
    s = level[site]
    hourly = s[s.index.minute == 0]
    d = pd.DataFrame({"site": site, "t": hourly.index, "now": hourly.values})
    for h in HORIZONS:
        d[f"y{h}"] = s.reindex(hourly.index + pd.Timedelta(hours=h)).values
    # Highest level over the next 6 hours, and how much of that window was recorded.
    ahead = s[::-1].rolling(24, min_periods=1)
    d["peak"] = ahead.max()[::-1].shift(-1).reindex(hourly.index).values
    seen = s.notna()[::-1].astype(float).rolling(24, min_periods=1).sum()[::-1].shift(-1).reindex(hourly.index).values
    d = d[d["now"].notna() & d[["y1", "y3", "y6"]].notna().all(axis=1) & (seen >= 20)]
    d = d[d["now"] < action].copy()
    d["flood6"] = d["peak"] >= action
    # When action stage is reached, and whether that is a new flood or a bob back
    # over the line within a day of the last time.
    over = s.index[(s >= action).values]
    n = over.searchsorted(d["t"], side="right")
    d["reach"] = pd.Series(over.append(pd.DatetimeIndex([pd.NaT]))[np.minimum(n, len(over))], index=d.index).where(d["flood6"])
    since = pd.Series(over, index=over).diff()  # gap since the previous reading over the line
    d["fresh"] = d["flood6"] & ~(since.reindex(pd.DatetimeIndex(d["reach"])).values <= pd.Timedelta(hours=24))
    # Active: the sensor moves 1+ ft in the 6 hours before or after, or floods.
    past = (s - s.shift(24)).reindex(d["t"]).values
    d["active"] = d["flood6"] | (d["peak"] - d["now"] >= 1) | (np.nan_to_num(past) >= 1)
    keep = d["active"] | (np.random.default_rng(seed).random(len(d)) < 1 / CALM_WEIGHT)
    d = d[keep]
    d["weight"] = np.where(d["active"], 1.0, CALM_WEIGHT)
    return d.drop(columns="peak")


def site_table():
    return pd.DataFrame.from_dict(STAGES, orient="index", columns=["name", "lat", "lng", "action", "minor"])


def main(years=YEARS, parts=("dev", "final")):
    raw = {k: clean(same_zero(k, v)) for k, v in read("level", TARGETS + HELPERS, years).items()}
    grid = pd.date_range(f"{years[0]}-01-01", f"{years[-1]}-12-31 23:45", freq="15min")
    level = pd.DataFrame({k: v.reindex(grid, method="ffill", tolerance=pd.Timedelta("45min")) if len(v) else pd.Series(np.nan, index=grid) for k, v in raw.items()})
    hours = pd.date_range(grid[0], grid[-1], freq="h")
    # A station with no report at all that hour stays missing; it is not zero rain.
    rain = pd.DataFrame({k: v[~v.index.duplicated()].reindex(hours) for k, v in read("rain", AIRPORTS, years).items()})
    ahead = pd.read_pickle(RAW / "forecast_day1.pkl").reindex(hours)
    sites = site_table()
    rows = pd.concat([rows_for(s, level, sites.loc[s, "action"], i) for i, s in enumerate(TARGETS)], ignore_index=True)
    rows = rows.sort_values(["t", "site"], ignore_index=True)

    for part, end in (("dev", "2023-12-31 23:59"), ("final", None)):
        if part not in parts:
            continue
        (DATA / part).mkdir(exist_ok=True)
        pd.to_pickle(dict(level=level[:end], rain=rain[:end], ahead=ahead[:end], sites=sites), DATA / part / "history.pkl")
        # Rows whose answer lies past the cut would need hidden data to check.
        r = rows if end is None else rows[rows["t"] <= pd.Timestamp(end) - pd.Timedelta(hours=6)]
        r.to_pickle(DATA / part / "rows.pkl")


if __name__ == "__main__":
    main(parts=sys.argv[1:] or ("dev", "final"))
