"""Score one variant without the leak check: own_history_forest_try.py NAME '{"leaf": 20}'"""
import json, sys, time
from pathlib import Path
HERE = Path(__file__).parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
import replay
from own_history_forest_lib import Forest
name, kw = sys.argv[1], json.loads(sys.argv[2])
history, rows = replay.load("dev")
t0 = time.time()
out = replay.cross_validate(lambda: Forest(**kw), history, rows, leak_check=False)
res = {"variant": name, **kw, "seconds": round(time.time() - t0), **{k: round(v, 3) for k, v in replay.score(rows, out).items()}}
out.to_pickle(HERE / f"try_{name}.pkl")
with open(HERE / "tries.jsonl", "a") as f: f.write(json.dumps(res) + "\n")
print(json.dumps(res), flush=True)
