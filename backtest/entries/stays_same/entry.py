"""Baseline: the water stays where it is. Less room before action stage = likelier flood."""
import numpy as np, pandas as pd

class Entry:
    def fit(self, history, rows):
        pass

    def predict(self, history, rows):
        room = rows["site"].map(history.sites["action"]).astype(float) - rows["now"]
        return pd.DataFrame({"level1": rows["now"], "level3": rows["now"], "level6": rows["now"], "p_flood": np.exp(-room / 3)})
