"""Scoring bench: same folds and score as race.py, inputs cached per fold. Usage: boosted_all_lab.py '{"cfg":..}' label"""
import sys, json, time
from pathlib import Path
HERE = Path(__file__).parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE)]
import numpy as np, pandas as pd, replay, entry as E, boosted_all_features as F

_build = F.build
def cached(history, rows, *learned):
    key = CACHE / f"{len(rows)}_{pd.util.hash_pandas_object(learned[2]).sum() % 10**10}_b.pkl"
    if key.exists(): return pd.read_pickle(key)
    X = _build(history, rows, *learned); X.to_pickle(key); return X
CACHE = HERE / "cache"; CACHE.mkdir(exist_ok=True)
F.build = cached

h, r = replay.load("dev")
if __name__ == "__main__":
    for a in sys.argv[1:]:
        label, cfg = a.split("=", 1); cfg = json.loads(cfg); t0 = time.time()
        if "tree" in cfg: cfg["tree"] = {**E.CONFIG["tree"], **cfg["tree"]}
        if "groups" in cfg: cfg["groups"] = tuple(cfg["groups"])
        out = replay.cross_validate(lambda: E.Entry(**{"levels": False, **cfg}), h, r, leak_check=False)
        out.to_pickle(CACHE / f"oof_{label}.pkl")
        s = replay.score(r, out)
        print(label, a, {k: round(v, 3) for k, v in s.items()}, round(time.time() - t0), "s", flush=True)
