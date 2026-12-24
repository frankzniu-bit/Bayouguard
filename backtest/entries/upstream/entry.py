"""Water arrives from upstream: per-sensor ridge on upstream changes at learned travel times, then one small flood classifier."""
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

# target -> gauges whose water flows past it. Order: nearest first.
UPSTREAM = {
    "08068800": ["08068740", "08068780", "08068720"],   # Cypress at Grant: House-Hahl, Little Cypress, Katy-Hockley
    "08069000": ["08068900", "08068800", "08068740"],   # Cypress at Westfield: Stuebner-Airline, Grant, House-Hahl
    "08073700": ["08073600"],                           # Buffalo at Piney Point: W Belt
    "08074000": ["08073700", "08073600"],               # Buffalo at Shepherd: Piney Point, W Belt
    "08074500": ["08074250", "08074150", "08074020"],   # Whiteoak at Heights: Brickhouse Gully, Cole Creek, Alabonson
    "08074810": ["08074760", "08074800"],               # Brays at Gessner: Alief, Keegans
    "08075000": ["08074810", "08074760", "08074800"],   # Brays at Main: Gessner, Alief, Keegans
    "08075500": ["08075400"],                           # Sims at Houston: Hiram Clarke
    "08075900": ["08075780"],                           # Greens at US 75: Cutten
    "08076000": ["08075900", "08075780"],               # Greens at US 59: US 75, Cutten
    "08076700": ["08076000", "08076500", "08076180"],   # Greens at Ley: US 59, Halls, Garners
}
# No gauge upstream (W Belt sits below the gated Addicks and Barker dams): nearest gauges only hint at shared rain.
NEIGHBORS = {
    "08068325": ["08068780", "08068800"],
    "08068720": ["08068740", "08068780"],
    "08072730": ["08072760", "08068740"],
    "08072760": ["08072730", "08074020"],
    "08073600": ["08074760", "08074020"],
    "08076997": ["08075400", "08074800"],
}
AIRPORTS = {"IAH": (29.98, -95.34), "HOU": (29.65, -95.28), "SGR": (29.62, -95.66), "DWH": (30.06, -95.55),
            "MCJ": (29.71, -95.39), "LVJ": (29.52, -95.24), "CXO": (30.35, -95.42)}
STEP = pd.Timedelta(minutes=15)
LAGS = np.arange(0, 49, 2)      # travel times tried, in quarter hours (0-12 h)


class Entry:
    use_upstream = True
    use_neighbors = True
    use_rain = True
    alpha = 1000.0                # ridge strength
    logit_alpha = 300.0        # classifier strength; both chosen on inner splits, see NOTES.md

    # ---------- lookups that only reach backwards ----------
    def _bind(self, history):
        self.arr = {c: history.level[c].values for c in history.level.columns}
        self.t0, self.n = history.level.index[0], len(history.level)
        r = history.rain
        self.rain_t0, self.rain_cols = r.index[0], list(r.columns)
        v = r.values
        self.rsum = np.vstack([np.zeros(v.shape[1]), np.nancumsum(v, axis=0)])
        self.rcnt = np.vstack([np.zeros(v.shape[1]), np.cumsum(~np.isnan(v), axis=0)])

    def _at(self, site, pos):
        ok = (pos >= 0) & (pos < self.n)
        out = np.full(len(pos), np.nan)
        out[ok] = self.arr[site][pos[ok]]
        return out

    def _rain(self, t, hours):
        """Rain total per airport over the last `hours`; missing where under half was reported."""
        k = ((t - self.rain_t0) // pd.Timedelta(hours=1)).values.astype(int) + 1
        k = np.clip(k, 0, len(self.rsum) - 1)
        j = np.maximum(k - hours, 0)
        cnt = self.rcnt[k] - self.rcnt[j]
        return np.where(cnt >= hours / 2, (self.rsum[k] - self.rsum[j]) * hours / np.maximum(cnt, 1), np.nan)

    def _partners(self, site):
        if site in UPSTREAM:
            return UPSTREAM[site] if self.use_upstream else []
        return NEIGHBORS[site] if self.use_neighbors else []

    # ---------- learned constants ----------
    def _constants(self, history, rows):
        years = rows["t"].dt.year.unique()
        lv = history.level[history.level.index.year.isin(years)]
        self.normal = lv.median()
        self.span = (lv.quantile(0.9995) - self.normal).clip(lower=1)
        self.action = history.sites["action"].astype(float)
        self.travel, self.corr = {}, {}
        for site, d in rows[rows["active"]].groupby("site"):
            pos = self._pos(d["t"])
            rise = self._at(site, pos) - self._at(site, pos - 4)
            for u in {**UPSTREAM, **NEIGHBORS}[site]:
                best = (-1, 0)
                for lag in LAGS:
                    up = self._at(u, pos - lag) - self._at(u, pos - lag - 4)
                    ok = ~np.isnan(rise + up)
                    if ok.sum() > 200:
                        best = max(best, (np.corrcoef(rise[ok], up[ok])[0, 1], -lag))
                self.travel[site, u], self.corr[site, u] = -best[1], best[0]

    def _pos(self, t):
        return ((t - self.t0) // STEP).values.astype(int)

    # ---------- features ----------
    def _level_features(self, site, d):
        """Everything in feet, except upstream levels, which are scaled to the target's range."""
        pos, now = self._pos(d["t"]), d["now"].values
        f = {"height": now - self.normal[site]}
        for q in (1, 2, 4, 8, 12, 24):
            f[f"rise{q}"] = now - self._at(site, pos - q)
        for h in (1, 3, 6):       # same hours yesterday: the tide
            f[f"tide{h}"] = self._at(site, pos - 99 + 4 * h) - self._at(site, pos - 99)
        for u in self._partners(site):
            k = self.span[site] / self.span[u]
            cur, lag = self._at(u, pos), self.travel[site, u]
            f[f"{u}_height"] = np.where(np.isnan(cur), f["height"], (cur - self.normal[u]) * k)
            for q in (2, 4, 12):
                f[f"{u}_rise{q}"] = np.where(np.isnan(cur), f[f"rise{q}"], (cur - self._at(u, pos - q)) * k)
            for h in (1, 3, 6):   # the part of the next h hours that has already passed the upstream gauge
                left = self._at(u, pos - lag)
                f[f"{u}_coming{h}"] = (self._at(u, pos - np.maximum(lag - 4 * h, 0)) - left) * k
        if self.use_rain:
            lat, lng = self.latlng[site]
            w = np.array([1 / ((lat - AIRPORTS[c][0]) ** 2 + (lng - AIRPORTS[c][1]) ** 2 + 0.003) for c in self.rain_cols])
            for hrs in (1, 2, 3, 6, 24, 72):
                r = self._rain(d["t"], hrs)
                f[f"rain{hrs}"] = np.nansum(r * w, axis=1) / np.maximum((~np.isnan(r) * w).sum(axis=1), 1e-9)
        return pd.DataFrame(f, index=d.index).fillna(0.0)

    def _flood_features(self, site, d, x, rise):
        room = self.action[site] - d["now"].values
        f = {"room": room, "room_share": room / (self.action[site] - self.normal[site]), "span": self.action[site] - self.normal[site]}
        for i, h in enumerate((1, 3, 6)):
            f[f"pred{h}"] = rise[:, i]
        f["short"] = room - rise[:, 2]
        f["short_share"] = f["short"] / f["span"]
        f["steady"] = room - 6 * x["rise4"].clip(lower=0).values
        for q in (1, 2, 4, 12):
            f[f"rise{q}"] = x[f"rise{q}"].values
        us = self._partners(site)
        if self.use_upstream or self.use_neighbors:
            for k in ("height", "rise2", "rise4", "rise12", "coming3", "coming6"):
                f[f"up_{k}"] = x[[f"{u}_{k}" for u in us]].max(axis=1).values if us else np.zeros(len(d))
        if self.use_rain:
            for hrs in (1, 2, 3, 6, 24, 72):
                f[f"rain{hrs}"] = x[f"rain{hrs}"].values
            f["rain_max1"] = np.nan_to_num(self._rain(d["t"], 1)).max(axis=1)
            f["rain_max3"] = np.nan_to_num(self._rain(d["t"], 3)).max(axis=1)
        return pd.DataFrame(f, index=d.index)

    # ---------- models ----------
    def _fit_levels(self, X, rows):
        out = {}
        for site, x in X.items():
            i = x.index.intersection(rows.index)
            d = rows.loc[i]
            y = d[["y1", "y3", "y6"]].values - d["now"].values[:, None]
            out[site] = make_pipeline(StandardScaler(), Ridge(self.alpha)).fit(x.loc[i], y)
        return out

    def fit(self, history, rows):
        self._bind(history)
        self.latlng = {s: (r["lat"], r["lng"]) for s, r in history.sites.iterrows()}
        self._constants(history, rows)
        X = {s: self._level_features(s, d) for s, d in rows.groupby("site")}
        # The classifier must see level forecasts as good as those it will get later: made for unseen years.
        year, rise = rows["t"].dt.year, pd.DataFrame(0.0, index=rows.index, columns=[0, 1, 2])
        for part in np.array_split(np.sort(year.unique()), 4):
            m = self._fit_levels(X, rows[~year.isin(part)])
            for s, x in X.items():
                i = x.index[year.loc[x.index].isin(part)]
                if len(i):
                    rise.loc[i] = m[s].predict(x.loc[i])
        self.levels = self._fit_levels(X, rows)
        F = pd.concat([self._flood_features(s, rows.loc[x.index], x, rise.loc[x.index].values) for s, x in X.items()]).loc[rows.index]
        y, w = rows["flood6"].values, rows["weight"].values
        self.clf = make_pipeline(StandardScaler(), LogisticRegression(alpha=self.logit_alpha, max_iter=2000))
        self.clf.fit(self._bend(F), y, logisticregression__sample_weight=w)
        return self

    @staticmethod
    def _bend(F):
        """Square-root squash, so one Harvey does not own the straight-line fit."""
        return np.sign(F) * np.sqrt(np.abs(F))

    def predict(self, history, rows):
        self._bind(history)
        out = []
        for site, d in rows.groupby("site"):
            x = self._level_features(site, d)
            rise = self.levels[site].predict(x)
            f = self._flood_features(site, d, x, rise)
            o = pd.DataFrame(d["now"].values[:, None] + rise, index=d.index, columns=["level1", "level3", "level6"])
            o["p_flood"] = self.clf.predict_proba(self._bend(f))[:, 1]
            out.append(o)
        return pd.concat(out)
