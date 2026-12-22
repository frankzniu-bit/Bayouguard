"""The hindsight twin: the winning model, but told the rain that actually fell in
the next 6 hours. It can never run live. It exists to answer one question after
a storm: would knowing the rain have fixed this mistake?"""
import numpy as np
import pandas as pd
from race import entry_class

Winner = entry_class("boosted_all")
import boosted_all_features as F  # importable once the entry is loaded


class Hindsight(Winner):
    def _inputs(self, history, rows):
        X = super()._inputs(history, rows)
        ports = [a for a in F.AIRPORTS if a in history.rain.columns]
        where = np.array([F.AIRPORTS[a] for a in ports])
        lat = rows["site"].map(history.sites["lat"]).astype(float).values[:, None]
        lng = rows["site"].map(history.sites["lng"]).astype(float).values[:, None]
        near = np.exp(-np.hypot((where[:, 0] - lat) * 111, (where[:, 1] - lng) * 96) / 12)
        total = 0
        for h in range(1, 7):
            r = history.rain[ports].reindex(pd.DatetimeIndex(rows["t"]).floor("h") + pd.Timedelta(hours=h)).values
            w = near * ~np.isnan(r)
            total = total + (w * np.nan_to_num(r)).sum(1) / np.maximum(w.sum(1), 1e-9)
            if h in (1, 3, 6):
                X[f"r_next{h}"] = total
        return X
