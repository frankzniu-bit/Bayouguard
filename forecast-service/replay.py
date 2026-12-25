"""The storm replay: what was known when, what happened next, and the score.

A forecast is made for one sensor at one moment `t`. An entry predicts
  level1, level3, level6   feet, 1/3/6 hours after t
  p_flood                  chance (0-1) the sensor reaches its NWS action stage
                           within 6 hours, given it is below it at t

Entry interface (entries/<name>/entry.py, class Entry):
  fit(history, rows)       rows carry the answers (y1, y3, y6, flood6)
  predict(history, rows)   rows have site, t and now only; return a DataFrame on rows.index
"""
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score

DATA = Path(__file__).parent / "data"
HORIZONS = (1, 3, 6)
ANSWERS = ["y1", "y3", "y6", "flood6", "reach", "fresh"]
# Built partly from the next 6 hours, so an entry may see them in fit but not in predict.
HINTS = ["active", "weight"]
OUTPUTS = ["level1", "level3", "level6", "p_flood"]
FOLDS = [(2015, 2020, 2025), (2016, 2021, 2026), (2017, 2022), (2018, 2023), (2019, 2024)]  # add new years here


@dataclass
class History:
    level: pd.DataFrame     # 15-minute, feet, one column per sensor (UTC)
    rain: pd.DataFrame      # hourly inches per airport, labelled by the hour's END
    ahead: pd.DataFrame     # hourly inches forecast a day earlier, labelled by the hour's END; from 2024-01
    sites: pd.DataFrame     # per target: name, lat, lng, action, minor

    def known_at(self, t):
        """Everything available at t. Day-ahead forecasts already cover the next 6 hours."""
        return History(self.level[:t], self.rain[:t], self.ahead[: t + pd.Timedelta(hours=6)], self.sites)

    def without(self, years):
        """The same history with these years blanked, so fit cannot learn from them."""
        blank = lambda d: d.where(pd.Series(~np.isin(d.index.year, years), index=d.index), axis=0)
        return History(blank(self.level), blank(self.rain), blank(self.ahead), self.sites)


def load(part):
    """part: 'dev' (2015-2023), or 'final' (all years, scored on 2024-2026)."""
    h = pd.read_pickle(DATA / part / "history.pkl")
    return History(**h), pd.read_pickle(DATA / part / "rows.pkl")


def predict(entry, history, rows):
    out = entry.predict(history, rows.drop(columns=ANSWERS + HINTS))
    out = out.reindex(rows.index)[OUTPUTS].astype(float)
    if out.isna().any().any():
        raise ValueError(f"missing predictions: {out.isna().sum().to_dict()}")
    if not out["p_flood"].between(0, 1).all():
        raise ValueError("p_flood outside 0-1")
    return out


def check_no_future(entry, history, rows, n=25, seed=0):
    """Predict again with everything after t deleted. Any change means a leak."""
    wet = rows[rows["flood6"]]
    pick = pd.concat([wet.sample(min(n // 2, len(wet)), random_state=seed), rows.sample(n - n // 2, random_state=seed)])
    pick = pick[~pick.index.duplicated()]
    full = predict(entry, history, rows).loc[pick.index]
    for i, row in pick.iterrows():
        alone = predict(entry, history.known_at(row["t"]), pick.loc[[i]])
        if not np.allclose(alone.values, full.loc[[i]].values, atol=1e-6):
            raise ValueError(f"FUTURE DATA LEAK at {row['site']} {row['t']}: {alone.values} vs {full.loc[[i]].values}")


def cross_validate(make_entry, history, rows, leak_check=True):
    """Every prediction comes from a model that never saw that year."""
    parts = []
    year = rows["t"].dt.year
    if not year.isin(sum(FOLDS, ())).all():
        raise ValueError("rows from a year that no fold covers")
    for k, years in enumerate(FOLDS):
        test = year.isin(years)
        entry = make_entry()
        entry.fit(history.without(years), rows[~test])
        parts.append(predict(entry, history, rows[test]))
        if leak_check and k == 2:
            check_no_future(entry, history, rows[test])
    return pd.concat(parts).reindex(rows.index)


def weeks(rows):
    """Week number. One storm hits many sensors for days, so weeks, not rows, are the independent samples."""
    return (rows["t"] - pd.Timestamp("2015-01-01")).dt.days // 7


def floods(rows):
    """One flood = one sensor reaching action stage for the first time in 24 hours."""
    f = rows[rows["fresh"]]
    return f.groupby(["site", "reach"]).ngroup()


def alert_threshold(rows, out, precision=0.5):
    """Lowest p_flood at which at least this share of alert hours are right."""
    d = pd.DataFrame({"p": out["p_flood"], "y": rows["flood6"], "w": rows["weight"]}).sort_values("p", ascending=False)
    hit = (d["y"] * d["w"]).cumsum() / d["w"].cumsum()
    ends = d["p"] != d["p"].shift(-1)
    ok = d.loc[ends & (hit >= precision), "p"]
    return float(ok.min()) if len(ok) else 1.01


def score(rows, out, threshold=None):
    threshold = alert_threshold(rows, out) if threshold is None else threshold
    active = rows["active"]
    f = floods(rows)
    r = rows.loc[f.index]
    alert = out.loc[f.index, "p_flood"] >= threshold
    lead = ((r["reach"] - r["t"]).dt.total_seconds() / 3600).where(alert).groupby(f).max()
    alerts = out["p_flood"] >= threshold
    w = rows["weight"]
    res = {"AP": average_precision_score(rows["flood6"], out["p_flood"], sample_weight=w)}
    res["floods"] = int(f.nunique())
    res["caught"] = float(lead.notna().mean())
    res["caught_3h"] = float((lead >= 3).mean())
    res["precision"] = float((w * (alerts & rows["flood6"])).sum() / max((w * alerts).sum(), 1e-9))
    res["brier_x1000"] = 1000 * float(np.average((out["p_flood"] - rows["flood6"]) ** 2, weights=w))
    for h in HORIZONS:
        res[f"err{h}"] = float((out[f"level{h}"] - rows[f"y{h}"])[active].abs().mean())
    res["err6_calm"] = float((out["level6"] - rows["y6"])[~active].abs().mean())
    rising = active & (rows["y3"] - rows["now"] >= 2)
    res["err3_rising"] = float((out["level3"] - rows["y3"])[rising].abs().mean())
    res["threshold"] = threshold
    return res


def compare(rows, a, b, n=400, seed=0):
    """AP of a minus AP of b, resampling whole weeks: (difference, low, high) at 90%."""
    s = weeks(rows).values
    order = np.argsort(s, kind="stable")
    groups = np.split(order, np.flatnonzero(np.diff(s[order])) + 1)
    y, w = rows["flood6"].values, rows["weight"].values
    pa, pb = a["p_flood"].values, b["p_flood"].values
    ap = lambda p, i: average_precision_score(y[i], p[i], sample_weight=w[i])
    rng, d = np.random.default_rng(seed), []
    for _ in range(n):
        i = np.concatenate([groups[g] for g in rng.integers(0, len(groups), len(groups))])
        if y[i].any():
            d.append(ap(pa, i) - ap(pb, i))
    every = np.arange(len(y))
    return ap(pa, every) - ap(pb, every), *np.quantile(d, [0.05, 0.95])
