"""What a moment looks like. Every number uses readings at or before t only."""
import numpy as np, pandas as pd

# Gauges upstream of (or, where none exists, next to) each target.
UPSTREAM = {
    "08068325": ["08068740"], "08068720": ["08068780"], "08068800": ["08068740", "08068780", "08068720"],
    "08069000": ["08068900", "08068800"], "08072730": ["08072760", "08068720"], "08072760": ["08072730"],
    "08073600": ["08072730", "08072760"], "08073700": ["08073600"], "08074000": ["08073700", "08074540", "08074500"],
    "08074500": ["08074020", "08074150", "08074250"], "08074810": ["08074760", "08074800"],
    "08075000": ["08074810", "08074760", "08074800"], "08075500": ["08075400"], "08075900": ["08075780"],
    "08076000": ["08075900", "08075780"], "08076700": ["08076000", "08076500", "08076180"], "08076997": ["08075400"],
}
AIRPORTS = {"IAH": (29.98, -95.34), "HOU": (29.645, -95.28), "SGR": (29.622, -95.657), "DWH": (30.062, -95.553),
            "MCJ": (29.714, -95.397), "LVJ": (29.52, -95.24), "CXO": (30.352, -95.414)}
H = pd.Timedelta(hours=1)


def features(history, rows, scale):
    """scale: feet of a big 6-hour rise per gauge, learned in fit."""
    start, end = rows["t"].min() - 40 * 24 * H, rows["t"].max()
    level = history.level[start:end]
    hourly = level[level.index.minute == 0]
    s = pd.Series(scale).reindex(level.columns)
    base = hourly.rolling(30 * 24, min_periods=48).quantile(0.3)
    col = {c: i for i, c in enumerate(level.columns)}
    j = rows["site"].map(col).values
    at = lambda lag: level.index.get_indexer(rows["t"] - lag)
    V = level.values / s.values
    V = np.vstack([V, np.full(V.shape[1], np.nan)])  # index -1: before the record starts
    now = V[at(0 * H), j]
    f = {}
    action = rows["site"].map(history.sites["action"]).astype(float).values
    f["room"] = (action - rows["now"].values) / s.values[j]
    B = np.vstack([base.values / s.values, np.full(V.shape[1], np.nan)])
    hb = hourly.index.get_indexer(rows["t"])
    f["above"] = now - B[hb, j]
    for name, lag in (("d30m", H / 2), ("d1", H), ("d3", 3 * H), ("d6", 6 * H), ("d24", 24 * H)):
        f[name] = now - V[at(lag), j]
    # Upstream and area-wide movement, on each gauge's own scale.
    i0, i1, i3 = at(0 * H), at(H), at(3 * H)
    def mean(x):
        n = np.isfinite(x).sum(1)
        return np.where(n > 0, np.nansum(x, 1) / np.maximum(n, 1), np.nan)
    up = np.full((len(rows), 3), np.nan)
    for site, ups in UPSTREAM.items():
        m = (rows["site"] == site).values
        if m.any():
            c = [col[u] for u in ups]
            a = V[i0[m]][:, c]
            up[m, 0] = mean(a - V[i1[m]][:, c])
            up[m, 1] = mean(a - V[i3[m]][:, c])
            up[m, 2] = mean(a - B[hb[m]][:, c])
    f["up1"], f["up3"], f["up_above"] = up.T
    f["area3"] = mean(np.clip(V[i0] - V[i3], -.5, 2))
    f["area_above"] = mean(np.clip(V[i0] - B[hb], -.5, 3))
    # Rain near the gauge: airports weighted by closeness, skipping silent ones.
    rain = history.rain[start:end]
    ports = list(rain.columns)
    ok = np.vstack([np.zeros(len(ports)), rain.notna().cumsum().values])
    tot = np.vstack([np.zeros(len(ports)), rain.fillna(0).cumsum().values])
    lat, lng = (rows["site"].map(history.sites[k]).astype(float).values for k in ("lat", "lng"))
    P = np.array([AIRPORTS[p] for p in ports])
    dist2 = (lat[:, None] - P[:, 0]) ** 2 + (0.87 * (lng[:, None] - P[:, 1])) ** 2
    w = 1 / (dist2 + 0.08 ** 2)
    r1 = rain.index.get_indexer(rows["t"]) + 1
    for name, n in (("r1", 1), ("r3", 3), ("r6", 6), ("r24", 24), ("r72", 72), ("r30d", 720)):
        r0 = np.maximum(r1 - n, 0)
        seen = ok[r1] - ok[r0]
        have = w * (seen >= 0.5 * np.minimum(n, r1)[:, None])
        f[name] = ((tot[r1] - tot[r0]) * have).sum(1) / np.maximum(have.sum(1), 1e-9)
    f["rmax3"] = (tot[r1] - tot[np.maximum(r1 - 3, 0)]).max(1)
    f = pd.DataFrame(f, index=rows.index)
    return f.fillna(0.0)
