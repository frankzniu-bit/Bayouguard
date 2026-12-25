"""What was knowable at t, one row per (sensor, moment). Prefixes: o_ own level, r_ rain, s_ other sensors."""
import numpy as np
import pandas as pd

AIRPORTS = {"IAH": (29.98, -95.34), "HOU": (29.65, -95.28), "SGR": (29.62, -95.66), "DWH": (30.06, -95.55),
            "MCJ": (29.71, -95.40), "LVJ": (29.52, -95.24), "CXO": (30.35, -95.41)}
# Sensors whose water reaches this one (or the nearest neighbours, where nothing gauged is upstream).
UPSTREAM = {
    "08068325": ["08068780", "08068740"], "08068720": ["08068740", "08072730"],
    "08068800": ["08068720", "08068740", "08068780"], "08069000": ["08068800", "08068900"],
    "08072730": ["08072760", "08068720"], "08072760": ["08072730", "08068740"],
    "08073600": ["08072730", "08072760"], "08073700": ["08073600"], "08074000": ["08073600", "08073700"],
    "08074500": ["08074020", "08074150", "08074250"], "08074810": ["08074760", "08074800"],
    "08075000": ["08074810", "08074760", "08074800"], "08075500": ["08075400"], "08075900": ["08075780"],
    "08076000": ["08075900", "08075780"], "08076700": ["08076000", "08076180", "08076500"],
    "08076997": ["08075400", "08075500"],
}
LAGS = {"15m": 0.25, "30m": 0.5, "1h": 1, "2h": 2, "3h": 3, "6h": 6, "12h": 12, "24h": 24}
RAIN_HOURS = (1, 2, 3, 6, 12, 24, 72, 168)


def learn_sites(history, years):
    """Per sensor, from the training years only: usual level and the size of a big storm."""
    lv = history.level[history.level.index.year.isin(years)]
    normal = lv.median()
    big = (lv.quantile(0.999) - normal).clip(lower=1)
    fastest = (lv - lv.shift(24)).quantile(0.9995).clip(lower=1)  # a 6-hour rise seen a few hours a year
    return normal, big, fastest


def nanstat(f, x):
    with np.errstate(all="ignore"):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return f(x, axis=1)


def build(history, rows, normal, big, fastest):
    names = list(history.level.columns)
    col = {n: i for i, n in enumerate(names)}
    ut, at = np.unique(rows["t"].values, return_inverse=True)
    ut = pd.DatetimeIndex(ut)
    site = rows["site"].map(col).values
    level = lambda h: history.level.reindex(ut - pd.Timedelta(hours=h)).values
    now = level(0)
    ago = {k: level(h) for k, h in LAGS.items()}
    own = rows["now"].values
    pick = lambda m: m[at, site]
    X = {}

    action = rows["site"].map(history.sites["action"]).astype(float).values
    usual = rows["site"].map(normal).astype(float).values
    X["o_gap"] = action - own
    X["o_above_usual"] = own - usual
    X["o_depth"] = action - usual
    for k in LAGS:
        X[f"o_d{k}"] = own - pick(ago[k])
    X["o_accel"] = X["o_d1h"] - (X["o_d2h"] - X["o_d1h"])
    hourly = [pick(level(h)) for h in range(0, 13)]
    X["o_best_hour"] = nanstat(np.nanmax, np.column_stack([hourly[i] - hourly[i + 1] for i in range(6)]))
    X["o_below_peak12"] = nanstat(np.nanmax, np.column_stack(hourly)) - own
    X["o_hours_left"] = (X["o_gap"] / np.clip(X["o_d1h"], 0.05, None)).clip(max=100)
    X["o_gap_after3h"] = X["o_gap"] - 3 * X["o_d1h"]
    X["o_hours_left_slow"] = (X["o_gap"] / np.clip(X["o_d3h"] / 3, 0.01, None)).clip(max=100)
    X["o_fastest"] = rows["site"].map(fastest).astype(float).values
    X["o_gap_share"] = X["o_gap"] / X["o_fastest"]

    # Rain. Summed by hand rather than rolled, so that a shortened history gives the same bits.
    ports = [a for a in AIRPORTS if a in history.rain.columns]
    lat = np.array([AIRPORTS[a][0] for a in ports]); lng = np.array([AIRPORTS[a][1] for a in ports])
    slat = rows["site"].map(history.sites["lat"]).astype(float).values[:, None]
    slng = rows["site"].map(history.sites["lng"]).astype(float).values[:, None]
    km = np.hypot((lat - slat) * 111, (lng - slng) * 96)
    near = np.exp(-km / 12)
    total, heard = np.zeros((len(ut), len(ports))), np.zeros((len(ut), len(ports)))
    rain = history.rain[ports]
    ended = ut.floor("h")  # rain is labelled by the hour's end, so this is the last full hour known at t
    for h in range(max(RAIN_HOURS)):
        r = rain.reindex(ended - pd.Timedelta(hours=h)).values
        total += np.nan_to_num(r)
        heard += ~np.isnan(r)
        if h + 1 in RAIN_HOURS:
            ok = heard >= (h + 1) / 2
            amount, ok = total[at], ok[at]
            w = near * ok
            with np.errstate(all="ignore"):
                X[f"r_near{h+1}"] = (w * amount).sum(1) / w.sum(1)
                if h + 1 in (1, 3, 6, 24):
                    X[f"r_max{h+1}"] = np.where(ok.any(1), np.where(ok, amount, -1).max(1), np.nan)
                    X[f"r_city{h+1}"] = (ok * amount).sum(1) / ok.sum(1)

    # Other sensors, each measured against its own usual level and its own big storm.
    n, b = normal.reindex(names).values, big.reindex(names).values
    high = (now - n) / b
    rise = {k: (now - ago[k]) / b for k in ("1h", "3h", "6h")}
    others = np.ones((len(names), len(names))) - np.eye(len(names))
    for k, m in {"high": high, **{f"rise{k}": v for k, v in rise.items()}}.items():
        seen, zero = (~np.isnan(m)).astype(float), np.nan_to_num(m)
        with np.errstate(all="ignore"):
            X[f"s_mean_{k}"] = ((zero @ others) / (seen @ others))[at, site]
        top = np.sort(np.where(seen > 0, m, -9), axis=1)[:, ::-1][at]
        mine = np.where(np.isnan(m), -9, m)[at, site]
        X[f"s_max_{k}"] = np.where(mine == top[:, 0], top[:, 1], top[:, 0])
        up = np.full((len(ut), len(names)), np.nan)
        for s, ups in UPSTREAM.items():
            up[:, col[s]] = nanstat(np.nanmax, m[:, [col[u] for u in ups]])
        X[f"s_up_{k}"] = pick(up)
    X["s_count_rising"] = ((np.nan_to_num(rise["1h"]) > 0.05) @ others)[at, site]
    return pd.DataFrame(X, index=rows.index).astype(np.float64)


# Direction the chance of a flood (or the rise) must move when the input grows, all else equal.
UP = ("o_d", "o_accel", "o_best_hour", "r_", "s_")
SIGN = {"o_gap": -1, "o_gap_after3h": -1, "o_hours_left": -1, "o_hours_left_slow": -1, "o_gap_share": -1, "o_fastest": 0, "o_depth": 0, "o_above_usual": 0, "o_below_peak12": 0,
        "o_d12h": 0, "o_d24h": 0, "o_accel": 0}


def signs(columns):
    return [SIGN.get(c, 1 if c.startswith(UP) else 0) for c in columns]


def set_threshold(X, gap):
    """Rewrite the inputs that mention action stage for a different (virtual) stage, `gap` feet above now."""
    X = X.copy()
    X["o_gap"] = gap
    X["o_hours_left"] = (gap / np.clip(X["o_d1h"], 0.05, None)).clip(upper=100)
    X["o_hours_left_slow"] = (gap / np.clip(X["o_d3h"] / 3, 0.01, None)).clip(upper=100)
    X["o_gap_after3h"] = gap - 3 * X["o_d1h"]
    X["o_gap_share"] = gap / X["o_fastest"]
    return X
