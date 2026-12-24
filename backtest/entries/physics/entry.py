"""Water model per sensor, corrected by each reading; its forecast and past misses give the flood odds."""
import numpy as np
import pandas as pd
import physics_model as pm
import physics_odds as po


class Entry:
    def fit(self, history, rows):
        # history also holds the held-out years, so everything below looks only at the years in rows.
        self.norms = pm.learn_norms(history, rows, history.sites)
        self.theta = pm.fit(history, self.norms, rows, history.sites)
        f = pm.forecast_rows(history, self.norms, self.theta, rows)
        self.odds = po.Logit().fit(f, rows["flood6"], rows["weight"])
        self.fix = po.LevelFix().fit(history, rows, self.levels(rows, f))

    def levels(self, rows, f):
        low, action = np.array([self.norms[s] for s in rows["site"]]).T
        return np.column_stack([pm.to_level(f[f"q{h}"].to_numpy(), low, action) for h in (1, 3, 6)])

    def predict(self, history, rows):
        f = pm.forecast_rows(history, self.norms, self.theta, rows)
        out = pd.DataFrame(self.fix.apply(history, rows, self.levels(rows, f)), index=rows.index, columns=["level1", "level3", "level6"])
        out["p_flood"] = self.odds.p(f)
        return out
