"""Baseline: the last hour's rate continues, as BayouGuard's 6-hour outlook assumes. Falling water is held level."""
import numpy as np, pandas as pd

class Entry:
    def fit(self, history, rows):
        pass

    def predict(self, history, rows):
        before = history.level.stack().reindex(pd.MultiIndex.from_arrays([rows["t"] - pd.Timedelta(hours=1), rows["site"]])).values
        rate = np.nan_to_num(rows["now"].values - before).clip(0)
        out = pd.DataFrame({f"level{h}": rows["now"] + rate * h for h in (1, 3, 6)}, index=rows.index)
        action = rows["site"].map(history.sites["action"]).astype(float)
        out["p_flood"] = 1 / (1 + np.exp(((action - out["level6"]) / 2).clip(-50, 50)))
        return out
