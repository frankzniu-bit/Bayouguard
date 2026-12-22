"""Score entries on 2015-2023, each year predicted by a model that never saw it.
  python race.py NAME [NAME ...]      add --quick to skip the leak check
"""
import importlib.util, json, sys, time
from pathlib import Path
import pandas as pd
import replay

HERE = Path(__file__).parent


def entry_class(name):
    folder = HERE / "entries" / name
    sys.path.insert(0, str(folder))
    spec = importlib.util.spec_from_file_location(f"entry_{name}", folder / "entry.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # so a trained model can be saved and loaded
    spec.loader.exec_module(mod)
    return mod.Entry


if __name__ == "__main__":
    names = [a for a in sys.argv[1:] if not a.startswith("--")]
    history, rows = replay.load("dev")
    base = replay.cross_validate(entry_class("keeps_rising"), history, rows, leak_check=False)
    for name in names:
        t0 = time.time()
        out = replay.cross_validate(entry_class(name), history, rows, leak_check="--quick" not in sys.argv)
        res = {"entry": name, "seconds": round(time.time() - t0), **{k: round(v, 3) for k, v in replay.score(rows, out).items()}}
        if name != "keeps_rising":
            res["AP_vs_keeps_rising_90%"] = [round(x, 3) for x in replay.compare(rows, out, base, n=200)]
        out.to_pickle(HERE / "entries" / name / "oof.pkl")
        (HERE / "entries" / name / "score.json").write_text(json.dumps(res, indent=1))
        print(json.dumps(res), flush=True)
