"""Random forests on one sensor's own past levels and the clock. No rain, no other sensors."""
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor

STEP = pd.Timedelta(minutes=15)
APP = ["current_level", "rate_of_rise", "level_1h_ago", "level_3h_ago", "level_6h_ago", "hour", "day_of_week"]


def past(history, rows, steps):
    """Level at each number of 15-minute steps before t (NaN before the record starts)."""
    level = history.level
    at = ((rows["t"] - level.index[0]) // STEP).values[:, None] - np.asarray(steps)[None, :]
    col = level.columns.get_indexer(rows["site"])[:, None]
    return np.where(at >= 0, level.values[np.clip(at, 0, None), col], np.nan)


def quiet(f, x):
    """nan-aware reduction; all-NaN rows give NaN without a warning."""
    empty = np.isnan(x).all(axis=1)
    return np.where(empty, np.nan, f(np.where(empty[:, None], 0, x), axis=1))


def clock(rows):
    local = rows["t"].dt.tz_localize("UTC").dt.tz_convert("America/Chicago")
    return local.dt.hour.values, local.dt.dayofweek.values, local.dt.month.values


def app_features(history, rows):
    """BayouGuard's seven inputs, raw feet."""
    now = rows["now"].values
    l1, l3, l6 = past(history, rows, [4, 12, 24]).T
    hour, day, _ = clock(rows)
    return pd.DataFrame(dict(zip(APP, [now, now - l1, l1, l3, l6, hour, day])), index=rows.index)


def app_relative(history, rows):
    """The same seven, with levels measured from the sensor's action stage."""
    x = app_features(history, rows)
    action = rows["site"].map(history.sites["action"]).astype(float).values
    for c in ("current_level", "level_1h_ago", "level_3h_ago", "level_6h_ago"):
        x[c] -= action
    return x


def rich_features(history, rows, normal):
    now = rows["now"].values
    action = rows["site"].map(history.sites["action"]).astype(float).values
    usual = rows["site"].map(normal).astype(float).values
    x = {"gap": action - now, "above": now - usual, "depth": action - usual}
    lags = [1, 2, 4, 8, 12, 24, 48, 96]
    for k, v in zip(lags, past(history, rows, lags).T):
        x[f"rise_{k / 4:g}h"] = now - v
    x["accel"] = 2 * x["rise_1h"] - x["rise_2h"]
    day = past(history, rows, range(0, 97))
    x["steepest"] = quiet(np.nanmax, day[:, :-4] - day[:, 4:])
    x["above_min24"] = now - quiet(np.nanmin, day)
    x["below_max24"] = quiet(np.nanmax, day) - now
    x["below_max72"] = quiet(np.nanmax, past(history, rows, range(0, 289, 4))) - now
    week = past(history, rows, range(0, 673, 8))
    x["week_mean"] = quiet(np.nanmean, week) - usual
    x["week_max"] = quiet(np.nanmax, week) - usual
    x["month_mean"] = quiet(np.nanmean, past(history, rows, range(0, 2881, 24))) - usual
    hour, _, month = clock(rows)
    x["hour"], x["month"] = hour, month
    return pd.DataFrame(x, index=rows.index)


def per_gap(x):
    """Features that depend on where the action stage is; recomputed for made-up stages."""
    x = x.copy()
    x["reach"] = x["rise_1h"].clip(lower=0.02) * 6 / x["gap"].clip(lower=0.05)
    x["reach3"] = x["rise_3h"].clip(lower=0.02) * 2 / x["gap"].clip(lower=0.05)
    x["filled"] = x["above"] / x["depth"]
    return x


class Forest:
    def __init__(self, features="rich", change=True, per_sensor=False, leaf=5, trees=300, stages=0, blend=False, only=None, levels=True):
        self.__dict__.update(locals())

    def x(self, history, rows):
        rows = rows[["site", "t", "now"]]  # 'active' and 'weight' were built from the answer: never read them here
        if self.features == "app":
            return app_features(history, rows)
        if self.features == "app_relative":
            return app_relative(history, rows)
        x = per_gap(rich_features(history, rows, self.normal))
        return x[self.only] if self.only else x

    def forest(self, kind, leaf=None):
        return kind(self.trees if kind is RandomForestClassifier else 100, min_samples_leaf=leaf or self.leaf, max_features="sqrt" if kind is RandomForestClassifier else 0.33, max_samples=None if kind is RandomForestClassifier else 0.25, n_jobs=2, random_state=0)

    def fit(self, history, rows):
        # fit() is handed every year's levels; keep to the training years.
        years = rows["t"].dt.year.unique()
        self.normal = history.level[history.level.index.year.isin(years)].median()
        x = self.x(history, rows)
        self.groups = {s: rows["site"] == s for s in rows["site"].unique()} if self.per_sensor else {None: rows["site"].notna()}
        self.clf, self.reg = {}, {}
        for s, m in self.groups.items():
            r = rows[m]
            y = r[["y1", "y3", "y6"]].values - (r["now"].values[:, None] if self.change else 0)
            if self.levels:
                self.reg[s] = self.forest(RandomForestRegressor, 5).fit(x[m].values, y, sample_weight=np.where(r["active"], 1.0, 4.0))
            self.clf[s] = []
            if not self.stages or self.blend:
                self.clf[s].append(self.forest(RandomForestClassifier).fit(x[m].values, r["flood6"].values, sample_weight=r["weight"].values))
            if self.stages:
                self.clf[s].append(self.fit_stages(history, r, x[m]))
        del self.groups

    def fit_stages(self, history, rows, x):
        """Also learn from made-up action stages, so every fast rise counts, not only the ones that hit the real stage."""
        peak = quiet(np.nanmax, past(history, rows, range(-24, 0))) - rows["now"].values
        keep = rows["t"].dt.year == (rows["t"] + pd.Timedelta(hours=6)).dt.year
        rng = np.random.default_rng(0)
        xs, ys, ws = [x.values], [rows["flood6"].values], [rows["weight"].values]
        for _ in range(self.stages):
            z = x.copy()
            # Made-up stage between 30% and 110% of the real height above normal, still above the water.
            depth = x["depth"].values * rng.uniform(0.3, 1.1, len(x))
            z["depth"], z["gap"] = depth, depth - x["above"].values
            ok = (keep & (z["gap"] > 0.05) & rows["active"]).values
            z = per_gap(z)[ok]
            xs.append(z.values); ys.append(peak[ok] >= z["gap"].values); ws.append(rows["weight"].values[ok] / self.stages)
        return self.forest(RandomForestClassifier).fit(np.vstack(xs), np.concatenate(ys), sample_weight=np.concatenate(ws))

    def predict(self, history, rows):
        x = self.x(history, rows)
        out = pd.DataFrame(np.nan, index=rows.index, columns=["level1", "level3", "level6", "p_flood"])
        for s in self.clf:
            m = (rows["site"] == s).values if s else np.ones(len(rows), bool)
            if not m.any():
                continue
            lv = self.reg[s].predict(x[m].values) + (rows["now"].values[m][:, None] if self.change else 0) if self.levels else np.repeat(rows["now"].values[m][:, None], 3, axis=1)
            p = np.mean([c.predict_proba(x[m].values)[:, list(c.classes_).index(True)] if True in c.classes_ else np.zeros(m.sum()) for c in self.clf[s]], axis=0)
            out.loc[m, :] = np.column_stack([lv, p])
        return out
