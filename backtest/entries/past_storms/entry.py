"""Find the past moments most like this one, and forecast what they did next."""
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pandas as pd
from past_storms_features import features

# How much each part of the picture counts when judging "alike".
WEIGHTS = dict(room=3, above=2, d30m=1, d1=2, d3=2, d6=1, d24=.5, up1=1.5, up3=1.5, up_above=1, area3=1, area_above=.7,
               r1=1, r3=1.5, r6=1, r24=.7, r72=.3, r30d=.5, rmax3=.7)
LINEAR = {"room", "above", "up_above", "area_above"}  # the rest are spiky: square root


class Entry:
    other_gauge = 1.0   # distance added when the match is another gauge
    cap = 3             # most matches taken from one storm week
    keep = 40           # matches used
    search = 300
    adjust = 0.5        # how far matched level rises are corrected for not being identical (levels only)
    blur = 0.08         # softness of "would have reached action stage here"

    def shape(self, f):
        f = f.round(9)
        x = {c: (f[c] if c in LINEAR else np.sign(f[c]) * np.sqrt(f[c].abs())) for c in WEIGHTS}
        return pd.DataFrame(x, index=f.index)

    def fit(self, history, rows):
        rows = rows.copy()
        s = history.level
        # Highest level in the next 6 hours, for the training moments only.
        peak = s[::-1].rolling(24, min_periods=1).max()[::-1].shift(-1)
        at, col = s.index.get_indexer(rows["t"]), s.columns.get_indexer(rows["site"])
        rows["peak"] = np.fmax(peak.values[at, col], rows["y1"])
        train = s[pd.Series(s.index.floor("D")).isin(set(rows["t"].dt.floor("D"))).values]
        swing = train - train.shift(24, freq="15min").reindex(train.index)
        # A large 6-hour rise per gauge (90th percentile of rises over half a foot): the common scale.
        self.scale = swing.where(swing > 0.5).quantile(0.9).to_dict()
        f = features(history, rows, self.scale)
        # Quiet moments are plentiful and alike: keep one in four, counted four times.
        busy = (f["d3"] > 0.03) | (f["up3"] > 0.03) | (f["r3"] > 0.05) | (f["room"] < 0.5)
        pick = busy | (np.arange(len(rows)) % 4 == 0)
        self.w = np.where(busy, 1.0, 4.0)[pick] * rows["weight"].values[pick]
        x = self.shape(f)[pick]
        self.mid, self.sd = x.mean(), x.std() + 1e-9
        self.metric = pd.Series(WEIGHTS, dtype=float)
        self.metric *= 4 / np.sqrt((self.metric ** 2).sum())
        self.x = self.place(x)
        self.lib = rows[pick].reset_index(drop=True)
        sc = self.lib["site"].map(self.scale).values
        self.week = ((self.lib["t"] - pd.Timestamp("2015-01-01")).dt.days // 7).values
        self.site = self.lib["site"].astype(int).values
        self.rise = np.column_stack([(self.lib[c] - self.lib["now"]) / sc for c in ("y1", "y3", "y6", "peak")])
        # What small differences in the picture are worth, so a match can be corrected for not being identical.
        z = np.column_stack([self.x, np.ones(len(self.x))]).astype(float)
        a = self.w.clip(max=4) * busy.values[pick]
        self.slope = np.linalg.solve((z * a[:, None]).T @ z + 10 * np.eye(z.shape[1]), (z * a[:, None]).T @ self.rise)
        self.guess = z @ self.slope

    def place(self, x):
        return ((x - self.mid) / self.sd * self.metric).values.astype(np.float32)

    def match(self, q, site):
        """Indices and distances of the kept matches, nearest first; at most `cap` per storm week."""
        d = np.maximum((q ** 2).sum(1)[:, None] + (self.x ** 2).sum(1)[None] - 2 * q @ self.x.T, 0)
        for s in np.unique(site):
            d[np.ix_(site == s, self.site != s)] += self.other_gauge
        i = np.argpartition(d, self.search, axis=1)[:, :self.search]
        # Exact distances for the finalists, so one row alone and a whole batch agree.
        dd = ((q[:, None].astype(float) - self.x[i]) ** 2).sum(2) + self.other_gauge * (site[:, None] != self.site[i])
        o = np.lexsort((i, dd), axis=1)
        i, dd = np.take_along_axis(i, o, 1), np.take_along_axis(dd, o, 1)
        wk = self.week[i]
        o = np.argsort(wk, axis=1, kind="stable")
        sw = np.take_along_axis(wk, o, 1)
        n = np.arange(self.search)[None]
        start = np.maximum.accumulate(np.where(np.diff(sw, axis=1, prepend=-1) != 0, n, 0), axis=1)
        nth = np.empty_like(o)
        np.put_along_axis(nth, o, n - start, 1)
        dd = np.where(nth < self.cap, dd, np.inf)
        o = np.argsort(dd, axis=1, kind="stable")[:, :self.keep]
        return np.take_along_axis(i, o, 1), np.take_along_axis(dd, o, 1)

    def weigh(self, i, d):
        ok = np.isfinite(d)
        wide = np.maximum(np.where(ok, d, 0).max(1, keepdims=True), 1e-6)
        w = np.where(ok, np.exp(-2 * np.where(ok, d, 0) / wide), 0) * self.w[i]
        return w / w.sum(1, keepdims=True)

    def predict(self, history, rows):
        f = features(history, rows, self.scale)
        q = self.place(self.shape(f))
        site, sc = rows["site"].astype(int).values, rows["site"].map(self.scale).values
        room = f["room"].values
        out = np.empty((len(rows), 4))

        def work(a):
            b = slice(a, a + 1000)
            i, d = self.match(q[b], site[b])
            here = np.column_stack([q[b], np.ones(len(i))]) @ self.slope
            rise = self.rise[i]
            rise[:, :, :3] += self.adjust * (here[:, None] - self.guess[i])[:, :, :3]
            out[b] = self.outcome(rise, self.weigh(i, d), room[b])

        with ThreadPoolExecutor(2) as pool:
            list(pool.map(work, range(0, len(rows), 1000)))
        out[:, :3] = rows["now"].values[:, None] + out[:, :3] * sc[:, None]
        return pd.DataFrame(out, index=rows.index, columns=["level1", "level3", "level6", "p_flood"])

    def outcome(self, rise, w, room):
        res = np.empty((len(w), 4))
        for h in range(3):
            o = np.argsort(rise[:, :, h], axis=1)
            r, c = np.take_along_axis(rise[:, :, h], o, 1), np.cumsum(np.take_along_axis(w, o, 1), 1)
            res[:, h] = r[np.arange(len(r)), (c >= 0.5 - 1e-9).argmax(1)]
        z = np.clip((rise[:, :, 3] - room[:, None]) / self.blur, -50, 50)
        res[:, 3] = np.clip((w / (1 + np.exp(-z))).sum(1), 0, 1)
        return res

    def explain(self, history, row, n=5):
        """The top matching past moments, one per storm week, and what the water did next."""
        rows = row.to_frame().T if isinstance(row, pd.Series) else row
        rows = rows.astype({"now": float, "t": "datetime64[us]"})
        q = self.place(self.shape(features(history, rows, self.scale)))
        i, d = self.match(q, rows["site"].astype(int).values)
        w = self.weigh(i, d)[0]
        m = self.lib.loc[i[0], ["site", "t", "now", "peak", "flood6"]].assign(week=self.week[i[0]], share=w, distance=d[0])
        m["name"] = m["site"].map(history.sites["name"])
        m["rose_ft"] = (m["peak"] - m["now"]).clip(lower=0).round(1)
        m = m[np.isfinite(m["distance"])].drop_duplicates("week").head(n)
        m["distance"] = m["distance"].round(2)
        return m[["t", "name", "now", "rose_ft", "flood6", "distance"]].reset_index(drop=True)
