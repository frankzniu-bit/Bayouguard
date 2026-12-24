"""A small water model per sensor: rain -> soil -> two hillslope stores -> channel, corrected by each reading.

Everything is in q = (depth above low water / depth at action stage)^B, so q = 1 is action stage.
Time runs in fixed calendar blocks (a week plus a 3-day warm-up), so a row's answer never depends on
which other rows are asked for.
"""
import numpy as np
import pandas as pd
from scipy.signal import lfilter

B = 2.3                        # flow grows faster than depth (Manning gives 5/3 for a flat bed, more for sloping banks)
SOIL_DAYS = 6.0                # soil memory
WARM, WEEK = 72, 168
EPOCH = pd.Timestamp("2015-01-01")
HOUR = pd.Timedelta(hours=1)
STEPS = 6
TREND = 1.0                    # the upstream gauge keeps changing at its last-hour rate for 3 more hours
AIRPORTS = {"IAH": (29.98, -95.36), "HOU": (29.64, -95.28), "SGR": (29.62, -95.66), "DWH": (30.06, -95.55),
            "MCJ": (29.71, -95.40), "LVJ": (29.52, -95.24), "CXO": (30.35, -95.41)}
# Gauges on the same channel or its tributaries, upstream of each sensor.
UP = {"08068800": ["08068740", "08068780"], "08069000": ["08068900", "08068800"], "08073700": ["08073600"],
      "08074000": ["08073700"], "08074500": ["08074020", "08074150", "08074250"], "08074810": ["08074760", "08074800"],
      "08075000": ["08074810"], "08075500": ["08075400"], "08075900": ["08075780"], "08076000": ["08075900"],
      "08076700": ["08076000", "08076180", "08076500"]}
#         G    kh    kc    c0   S    g1  g0  gr  rho  f    up x3        stations
PRIOR = np.array([np.log(.3), np.log(1.5), np.log(6), -.8, np.log(3), .5, .2, .2, 0, np.log(.7), np.log(.05), np.log(.05), np.log(.05)])
SPREAD = np.array([1, .5, .4, 1, .7, .3, .3, .3, 1, .7, 1.5, 1.5, 1.5] + [1.0] * 7)
NP = 20


def km(a, b):
    return np.hypot((a[0] - b[0]) * 111, (a[1] - b[1]) * 96)


def prior(site, sites):
    here = (sites.loc[site, "lat"], sites.loc[site, "lng"])
    return np.r_[PRIOR, [-km(here, AIRPORTS[a]) / 20 for a in AIRPORTS]]


def fill_rain(rain):
    """A silent station takes the distance-weighted mean of the ones that reported that hour."""
    R = rain[list(AIRPORTS)].to_numpy()
    seen = np.isfinite(R)
    pts = list(AIRPORTS.values())
    K = np.array([[np.exp(-km(a, b) / 20) for b in pts] for a in pts])
    est = np.nan_to_num(R) @ K / np.maximum(seen @ K, 1e-9)
    return np.where(seen, R, est)


def to_q(level, low, action):
    return (((level - low) / (action - low)).clip(0)) ** B


def to_level(q, low, action):
    return low + (action - low) * np.maximum(q, 0) ** (1 / B)


class Inputs:
    """Hourly inputs cut into blocks for the (site, week) pairs asked for."""

    def __init__(self, history, norms, pairs):
        self.site = [p[0] for p in pairs]
        start = history.rain.index[0]
        n = len(history.rain)
        R = fill_rain(history.rain)
        keep = np.exp(-1 / (24 * SOIL_DAYS))
        A = lfilter([1], [1, -keep], R, axis=0)
        off = int((EPOCH - start) / HOUR)
        at = np.array([p[1] * WEEK - WARM for p in pairs])[:, None] + np.arange(WARM + WEEK) + off
        ok = (at >= 0) & (at < n)
        ix = at.clip(0, n - 1)
        self.R = np.where(ok[..., None], R[ix], 0)
        self.A = np.where(ok[..., None], A[ix], 0)
        L = history.level
        whole = L[L.index.minute == 0].reindex(history.rain.index)
        before = L[L.index.minute == 45]
        before = before.set_axis(before.index + pd.Timedelta(minutes=15)).reindex(history.rain.index)
        shape = at.shape
        self.q, self.dq, self.up = np.empty(shape), np.empty(shape), np.zeros((3, *shape))
        near = whole.ffill(limit=12)
        for s in dict.fromkeys(self.site):
            b = [i for i, x in enumerate(self.site) if x == s]
            q = to_q(whole[s].to_numpy(), *norms[s])
            d = q - to_q(before[s].to_numpy(), *norms[s])
            self.q[b], self.dq[b] = np.where(ok[b], q[ix[b]], np.nan), np.where(ok[b], d[ix[b]], np.nan)
            for j, u in enumerate(UP.get(s, [])):
                v = np.nan_to_num(to_q(near[u].to_numpy(), *norms[u]))
                self.up[j][b] = np.where(ok[b], v[ix[b]], 0)
        self.has = np.array([[len(UP.get(s, [])) > j for s in self.site] for j in range(3)], float)


def constants(th):
    """th: (..., NP) -> dict of (..., 1) physical values."""
    e = lambda i: np.exp(th[..., i])
    s = lambda i: 1 / (1 + np.exp(-th[..., i]))
    w = np.exp(th[..., 13:] - th[..., 13:].max(-1, keepdims=True))
    return dict(G=e(0), a=np.exp(-1 / e(1)), ac=np.exp(-1 / e(2)), c0=s(3), S=e(4), g1=th[..., 5], g0=th[..., 6], gr=th[..., 7],
                rho=s(8), f=e(9), up=np.stack([e(10), e(11), e(12)]), w=w / w.sum(-1, keepdims=True))


def run(x, th):
    """Filter through every block. th: (variants, blocks, NP). Returns stored states at every hour."""
    c = constants(th)
    a, ac, G = c["a"], c["ac"], c["G"]
    P = np.einsum("btk,vbk->tvb", x.R, c["w"], optimize=True)
    M = np.einsum("btk,vbk->tvb", x.A, c["w"], optimize=True)
    C = G * (c["c0"] + (1 - c["c0"]) * M / (M + c["S"]))
    U = C * P
    V = np.einsum("jvb,jb,jbt->tvb", c["up"], x.has, x.up, optimize=True)
    T = x.q.shape[1]
    seen, q = np.isfinite(x.q), np.nan_to_num(x.q)
    rseen, dq = np.isfinite(x.dq), np.nan_to_num(x.dq)
    k = a / (1 - a)
    g1, g0, gr = c["g1"] * k, c["g0"] * k, 4 * c["gr"] * k
    s2 = np.broadcast_to(q[:, 0], a.shape).copy()
    s1 = s2 * (1 - ac) * k
    s0 = np.zeros_like(s2)
    S = np.empty((T, 3, *a.shape))
    b, bc = 1 - a, 1 - ac
    for t in range(T):
        s0 = s0 + U[t]
        o0 = b * s0
        s0 = s0 - o0
        s1 = s1 + o0 + V[t]
        o1 = b * s1
        s1 = s1 - o1
        s2 = s2 + o1
        o2 = bc * s2
        s2 = s2 - o2
        e = (q[:, t] - s2) * seen[:, t]
        r = (dq[:, t] - (o1 - o2) / 4) * rseen[:, t]
        s2 = s2 + e
        s1 = s1 + g1 * e + gr * r
        s0 = s0 + g0 * e
        S[t, 0], S[t, 1], S[t, 2] = s0, s1, s2
    return dict(S=S, P=P, C=C, V=V, c=c)


def forecast(out, t, b, ahead="fade"):
    """Run the stores on for 6 hours from hour t of block b. (hours, variants, rows)
    ahead: rain to come. "fade" is the fitted guess, "none" stops now, "inch" is 1 inch over the next 2 hours."""
    c = {k: (v[..., b] if k != "w" else v) for k, v in out["c"].items()}
    # advanced indexing around a slice puts rows first
    s0, s1, s2 = (out["S"][t, i, :, b].T for i in range(3))
    P = (out["P"][t, :, b] + out["P"][np.maximum(t - 1, 0), :, b]).T / 2 * c["f"]
    C, V = out["C"][t, :, b].T, out["V"][t, :, b].T
    dV = V - out["V"][np.maximum(t - 1, 0), :, b].T
    q = []
    for i in range(STEPS):
        P = P * c["rho"] if ahead == "fade" else np.full_like(s0, .5 if ahead == "inch" and i < 2 else 0)
        s0 = s0 + C * P
        o0 = (1 - c["a"]) * s0
        s0 = s0 - o0
        s1 = s1 + o0 + np.maximum(V + TREND * min(i + 1, 3) * dV, 0)
        o1 = (1 - c["a"]) * s1
        s1 = s1 - o1
        s2 = (s2 + o1) * c["ac"]
        q.append(s2)
    return np.stack(q)


def place(rows):
    """Block number (week) and hour inside the block for each row."""
    h = ((rows["t"] - EPOCH) // HOUR).to_numpy()
    return h // WEEK, h % WEEK + WARM


def learn_norms(history, rows, sites):
    """Low water per gauge, and the level that counts as full, from the training years only."""
    lv = history.level[history.level.index.year.isin(rows["t"].dt.year.unique())]
    low, high = lv.quantile(.05), lv.quantile(.999)
    return {s: (low[s], sites["action"].get(s, high[s])) for s in lv}


def fit(history, norms, rows, sites, iters=12, delta=0.08, floor=0.03, log=None):
    """Fit all sensors side by side: damped Gauss-Newton on 1, 3 and 6 h errors, pulled toward the priors."""
    names = list(sites.index)
    week, hour = place(rows)
    d = rows.assign(week=week, hour=hour)
    d = d[d["active"]]
    pairs, ti, bi, Y, own = [], [], [], [], []
    for s in names:
        r = d[d["site"] == s]
        y = np.stack([to_q(r[c].to_numpy(), *norms[s]) for c in ("y1", "y3", "y6")])
        top = pd.Series(y.max(0)).groupby(r["week"].to_numpy()).max()
        good = top[top >= floor].index
        num = {w: len(pairs) + i for i, w in enumerate(good)}
        pairs += [(s, w) for w in good]
        m = r["week"].isin(good).to_numpy()
        ti.append(r["hour"].to_numpy()[m]); bi.append(r["week"][m].map(num).to_numpy()); Y.append(y[:, m])
        own.append(np.full(m.sum(), names.index(s)))
    ti, bi, Y, own = np.concatenate(ti), np.concatenate(bi).astype(int), np.concatenate(Y, 1), np.concatenate(own)
    x = Inputs(history, norms, pairs)
    of = np.array([names.index(p[0]) for p in pairs])
    P0 = np.stack([prior(s, sites) for s in names])
    lam = np.full(len(names), 1e-2)
    hrs = np.array([0, 2, 5])
    n = len(names)

    def cost(r, th):
        a = np.abs(r) / delta
        rho = np.where(a < 1, a**2 / 2, a - .5)
        return np.bincount(own, rho.sum(0), n) + .5 * (((th - P0) / SPREAD) ** 2).sum(1)

    eps = 1e-3
    theta = P0.copy()
    D = np.concatenate([np.zeros((1, NP)), eps * np.eye(NP)])
    for it in range(iters):
        out = run(x, (theta[None] + D[:, None])[:, of])
        F = forecast(out, ti, bi)[hrs]                     # 3, NP+1, rows
        r = F[:, 0] - Y
        J = (F[:, 1:] - F[:, :1]) / eps
        cur = cost(r, theta)
        w = np.minimum(1, delta / np.maximum(np.abs(r), 1e-12)) / delta**2
        H, g = np.empty((n, NP, NP)), np.empty((n, NP))
        for s in range(n):
            m = own == s
            j = J[:, :, m].transpose(0, 2, 1).reshape(-1, NP)
            ww, rr = w[:, m].ravel(), r[:, m].ravel()
            H[s] = (j * ww[:, None]).T @ j + np.diag(1 / SPREAD**2)
            g[s] = j.T @ (ww * rr) + (theta[s] - P0[s]) / SPREAD**2
        # Try several damping levels at once and keep each sensor's best.
        tries = np.array([.01, .1, 1, 10, 100, 1000])
        cand = np.stack([[theta[s] - np.clip(np.linalg.solve(H[s] + lam[s] * m * np.diag(np.diag(H[s])), g[s]), -1, 1) for s in range(n)] for m in tries])
        F = forecast(run(x, cand[:, of]), ti, bi)[hrs]
        cs = np.stack([cost(F[:, v] - Y, cand[v]) for v in range(len(tries))])
        cs = np.where(np.isfinite(cs), cs, np.inf)
        k = cs.argmin(0)
        better = cs[k, range(n)] < cur
        theta = np.where(better[:, None], cand[k, range(n)], theta)
        lam = np.clip(np.where(better, lam * tries[k], lam * 100), 1e-6, 1e4)
        new = np.minimum(cs[k, range(n)], cur)
        if log:
            log(it, cur.sum(), new.sum(), len(pairs), len(ti))
        if (cur.sum() - new.sum()) < 1e-3 * cur.sum():
            break
    return dict(zip(names, theta))


def forecast_rows(history, norms, theta, rows, chunk=1500):
    """q for the next 6 hours and the model's inner state, for every row."""
    week, hour = place(rows)
    key = pd.MultiIndex.from_arrays([rows["site"], week])
    codes, uniq = pd.factorize(key)
    cols = [f"q{i}" for i in range(1, 7)] + ["q", "region", "region3", "need"]
    res = np.empty((len(rows), len(cols)))
    for i in range(0, len(uniq), chunk):
        pairs = list(uniq[i:i + chunk])
        m = (codes >= i) & (codes < i + chunk)
        x = Inputs(history, norms, pairs)
        out = run(x, np.stack([theta[s] for s, _ in pairs])[None])
        t, b = hour[m], codes[m] - i
        F = forecast(out, t, b)[:, 0].T
        dry, inch = (forecast(out, t, b, a)[:, 0] for a in ("none", "inch"))
        need = (np.maximum(1 - dry, 0) / np.maximum(inch - dry, 1e-4)).min(0)   # inches that would cause a flood
        last3 = np.maximum(t[:, None] - np.arange(3), 0)
        R3 = x.R[b[:, None], last3]
        res[m] = np.column_stack([F, out["S"][t, 2, 0, b], R3[:, 0].max(1), R3.sum(1).max(1), need])
    return pd.DataFrame(res, index=rows.index, columns=cols).assign(site=rows["site"])
