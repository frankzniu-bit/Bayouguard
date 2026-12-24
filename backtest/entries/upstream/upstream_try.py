"""Score named variants (class attributes) without the referee's leak check; append to upstream_tries.jsonl."""
import json, sys, time
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).parents[2])); sys.path.insert(0, str(Path(__file__).parent))
import replay
from entry import Entry, UPSTREAM

def run(name, **kw):
    t0 = time.time(); E = type("V", (Entry,), kw)
    out = replay.cross_validate(E, H, R, leak_check=False)
    out.to_pickle(Path(__file__).parent / f"upstream_oof_{name}.pkl")
    s = {k: round(v, 3) for k, v in replay.score(R, out).items()}
    on = R["site"].isin(UPSTREAM)
    s["AP_partnered"] = round(replay.score(R[on], out[on])["AP"], 3); s["AP_headwater"] = round(replay.score(R[~on], out[~on])["AP"], 3)
    line = json.dumps({"variant": name, **kw, "sec": round(time.time() - t0), **s}); print(line, flush=True)
    with open(Path(__file__).parent / "upstream_tries.jsonl", "a") as f: f.write(line + "\n")
    return out

if __name__ == "__main__":
    H, R = replay.load("dev")
    for spec in sys.argv[1:]:
        name, kw = spec.split(":", 1)
        run(name, **eval(f"dict({kw})"))
