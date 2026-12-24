"""Two ways to use real rain forecasts when only 2024+ forecasts were archived.

odds       The hindsight twin knows how bayous react to rain. Feed it the rain that
           followed similar forecasts in other years, many times over, and average.
rehearsed  Train on every storm since 2015 with a stand-in forecast: one that was really
           issued before a similar amount of rain, in a year not being tested.
"""
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from hindsight import Hindsight, Winner, F

POINTS = {"west": (29.78, -95.65), "center": (29.76, -95.40), "north": (30.0, -95.5), "south": (29.62, -95.35), "northeast": (29.95, -95.25)}
NEXT = ["r_next1", "r_next3", "r_next6"]


def near_sum(table, places, sites, rows, start, stop):
    """Inches near each sensor over hours start..stop after t (0 = the hour ending at t)."""
    cols = [c for c in places if c in table.columns]
    where = np.array([places[c] for c in cols])
    lat, lng = (rows["site"].map(sites[k]).astype(float).values[:, None] for k in ("lat", "lng"))
    near = np.exp(-np.hypot((where[:, 0] - lat) * 111, (where[:, 1] - lng) * 96) / 12)
    hour, total = pd.DatetimeIndex(rows["t"]).floor("h"), 0
    for h in range(start, stop + 1):
        r = table[cols].reindex(hour + pd.Timedelta(hours=h)).values
        w = near * ~np.isnan(r)
        with np.errstate(all="ignore"):
            total = total + (w * np.nan_to_num(r)).sum(1) / w.sum(1)
    return total


def fell(h, rows):
    return np.column_stack([near_sum(h.rain, F.AIRPORTS, h.sites, rows, 1, n) for n in (1, 3, 6)])


def forecast(h, rows):
    return np.column_stack([near_sum(h.ahead, POINTS, h.sites, rows, 1, n) for n in (1, 3, 6)] + [near_sum(h.ahead, POINTS, h.sites, rows, -5, 0)])


def recent(h, rows):
    return np.column_stack([near_sum(h.rain, F.AIRPORTS, h.sites, rows, -n, 0) for n in (0, 2)])


class Library:
    """Past moments where both the forecast and the rain that followed are known."""

    def __init__(self, h, skip_years, seed=0):
        t = h.ahead.dropna().index
        t = t[~t.year.isin(np.atleast_1d(skip_years))]
        names = np.array([s for s in h.sites.index])
        rng = np.random.default_rng(seed)
        rows = pd.DataFrame({"t": np.repeat(t, 3), "site": names[rng.integers(len(names), size=3 * len(t))]})
        a, b, c = fell(h, rows), forecast(h, rows), recent(h, rows)
        ok = ~np.isnan(np.column_stack([a, b, c])).any(1)
        self.fell, self.forecast, self.recent = a[ok], b[ok], c[ok]

    def alike(self, known, wanted, k):
        """Indices of the k library moments whose `known` columns look most like `wanted`."""
        rng = np.random.default_rng(1)
        lib = np.sqrt(known) + rng.normal(0, 0.01, known.shape)  # breaks the ties among dry hours
        q = np.sqrt(np.nan_to_num(wanted)) + rng.normal(0, 0.01, wanted.shape)
        return cKDTree(lib).query(q, k=k)[1]


def odds(twin, h, rows, library, k=40):
    X = twin._inputs(h, rows)
    idx = library.alike(np.column_stack([library.forecast, library.recent]), np.column_stack([forecast(h, rows), recent(h, rows)]), k)
    p, rise = np.zeros(len(rows)), {n: np.zeros((k, len(rows))) for n in (1, 3, 6)}
    for j in range(k):
        X[NEXT] = library.fell[idx[:, j]]
        p += np.mean([m.predict_proba(X)[:, 1] for m in twin.flood], axis=0) / k
        for n in rise:
            rise[n][j] = twin.rise[n].predict(X)
    out = pd.DataFrame({f"level{n}": rows["now"].values + np.median(rise[n], axis=0) for n in rise}, index=rows.index)
    out["p_flood"] = p
    return out


class Rehearsed(Winner):
    """Set `library` before fit."""

    def __init__(self, library, draw=2, **changes):
        super().__init__(**changes)
        self.library, self.draw, self.fitting, self.rehearsing = library, draw, False, False

    def _fit(self, h, rows):
        self.fitting = True
        super()._fit(h, rows)
        self.fitting = False

    def _inputs(self, h, rows):
        X = super()._inputs(h, rows)
        if self.fitting or self.rehearsing:
            idx = self.library.alike(self.library.fell, fell(h, rows), 20)
            pick = idx[np.arange(len(idx)), np.random.default_rng(self.draw).integers(20, size=len(idx))]
            fc = self.library.forecast[pick]
        else:
            fc = forecast(h, rows)
        X[["r_fc1", "r_fc3", "r_fc6"]] = fc[:, :3]
        return X


def train(year):
    """Train on storms through `year` and save as a challenger, next to the champion's versions."""
    import hashlib, json, pickle
    from pathlib import Path
    import loop, replay
    h, rows = replay.load("final")
    library = Library(h, ())
    rows = rows[rows["t"].dt.year <= year]
    h = replay.History(*[d[: f"{year}-12-31 23:59"] for d in (h.level, h.rain, h.ahead)], h.sites)

    def stand_in():
        m = Rehearsed(library, levels=False)
        m.rehearsing = True
        return m

    past = replay.cross_validate(stand_in, h, rows, leak_check=False)  # only sets the alert cutoff
    m = Rehearsed(library)
    m.fit(h, rows)
    code = Path(__file__).read_bytes() + loop.version_name(year).encode()
    name = f"rain_ahead-{year}-{hashlib.sha1(code).hexdigest()[:6]}"
    folder = loop.MODELS / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "model.pkl").write_bytes(pickle.dumps(m))
    (folder / "card.json").write_text(json.dumps({"version": name, "trained_through": year, "threshold": replay.score(rows, past)["threshold"]}, indent=1))
    print(name)


if __name__ == "__main__":
    import sys
    import rain_ahead  # so the saved model is found under this name, not __main__
    rain_ahead.train(int(sys.argv[1]))
