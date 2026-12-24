"""The champion's recipe plus the Weather Service's own rain forecast, as issued.

Forecasts exist for every storm since 2015, so nothing has to be simulated.
A run is used only from READY hours after its start time: it takes hours to publish.
"""
import numpy as np
import pandas as pd

from hindsight import Winner, F

READY = 6
INCHES = np.array([0, 0.05, 0.17, 0.37, 0.75, 1.5, 2.5])  # middle of each forecast category
LEADS = 48


class Forecasts:
    """rate[station][run, h] and chance[station][run, h] for the hour ending h hours after the run."""

    def __init__(self, tables):
        self.stations = list(tables)
        runs = [d["runtime"] for d in tables.values()]
        self.start = min(r.min() for r in runs).floor("D")
        n = int((max(r.max() for r in runs) - self.start) / pd.Timedelta(hours=6)) + 1
        self.rate = np.full((len(tables), n, LEADS + 1), np.nan)
        self.chance = self.rate.copy()
        for i, d in enumerate(tables.values()):
            run = ((d["runtime"] - self.start) / pd.Timedelta(hours=6))
            lead = ((d["ftime"] - d["runtime"]) / pd.Timedelta(hours=1))
            ok = (run % 1 == 0) & (lead <= LEADS) & (lead >= 6)
            run, lead, d = run[ok].astype(int).values, lead[ok].astype(int).values, d[ok]
            q = d["q06"].values
            amount = np.where(np.isnan(q), np.nan, INCHES[np.clip(np.nan_to_num(q), 0, 6).astype(int)]) / 6
            for back in range(6):  # each value covers the 6 hours before its time
                self.rate[i, run, lead - back] = amount
                self.chance[i, run, lead - back] = d["p06"].values

    def window(self, t, first, last):
        """Per station: inches and mean chance over hours first..last after t, from the newest usable run."""
        hour = (pd.DatetimeIndex(t).floor("h") - self.start) / pd.Timedelta(hours=1)
        hour = np.asarray(hour).astype(int)
        inches, chance = (np.full((len(t), len(self.stations)), np.nan) for _ in range(2))
        for older in range(3):  # a missing run falls back to the one before
            run = (hour - READY) // 6 - older
            lead = hour - run * 6
            good = (run >= 0) & (run < self.rate.shape[1]) & (lead + last <= LEADS)
            for table, out in ((self.rate, inches), (self.chance, chance)):
                x = np.full((last - first + 1, len(t), len(self.stations)), np.nan)
                for j, h in enumerate(range(first, last + 1)):
                    x[j, good] = table[:, run[good], lead[good] + h].T
                got = x.sum(0) if out is inches else x.mean(0)
                fill = np.isnan(out) & ~np.isnan(got)
                out[fill] = got[fill]
        return inches, chance


def load():
    from fetch import RAW
    from fetch_nws import STATIONS
    return Forecasts({s: pd.concat([pd.read_pickle(f) for f in sorted(RAW.glob(f"nws_{s}_*.pkl"))]) for s in STATIONS})


def spread(values, stations, sites, rows):
    where = np.array([F.AIRPORTS[s] for s in stations])
    lat, lng = (rows["site"].map(sites[k]).astype(float).values[:, None] for k in ("lat", "lng"))
    w = np.exp(-np.hypot((where[:, 0] - lat) * 111, (where[:, 1] - lng) * 96) / 12) * ~np.isnan(values)
    with np.errstate(all="ignore"):
        return (w * np.nan_to_num(values)).sum(1) / w.sum(1)


class NwsRain(Winner):
    forecasts = None  # set before use; not saved with the model

    def _inputs(self, h, rows):
        X = super()._inputs(h, rows)
        t, back = np.unique(rows["t"].values, return_inverse=True)
        f = type(self).forecasts
        for name, a, b in (("3", 1, 3), ("6", 1, 6), ("12", 7, 12)):
            inches, chance = (v[back] for v in f.window(t, a, b))
            X[f"r_nws_in{name}"] = spread(inches, f.stations, h.sites, rows)
            X[f"r_nws_p{name}"] = spread(chance, f.stations, h.sites, rows)
        return X
