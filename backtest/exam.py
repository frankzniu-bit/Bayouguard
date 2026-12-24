"""The final exam: train on 2015-2023, score once on 2024-2026.
  python exam.py run NAME     one entry
  python exam.py report       ranking and winner

The rule was fixed before any exam score was seen: highest AP wins, but if the
90% interval of its lead over a simpler entry includes 0, the simpler one wins.
Alert thresholds come from 2015-2023, so the exam's catch rates are fair.
"""
import json, sys, time
import pandas as pd
import replay
from race import HERE, entry_class

SIMPLEST_FIRST = ["simple_rules", "upstream", "own_history_forest", "past_storms", "physics", "boosted_all", "neural_curve"]
BASELINES = ["stays_same", "keeps_rising"]
OUT = HERE / "data" / "exam"


def run(name):
    t0 = time.time()
    OUT.mkdir(exist_ok=True)
    history, rows = replay.load("dev")
    oof = replay.cross_validate(entry_class(name), history, rows, leak_check=False)
    dev = replay.score(rows, oof)
    entry = entry_class(name)()
    entry.fit(history, rows)
    full, all_rows = replay.load("final")
    test = all_rows[all_rows["t"] >= "2024-01-01"]
    pred = replay.predict(entry, full, test)
    replay.check_no_future(entry, full, test)
    res = {"dev": dev, "exam": replay.score(test, pred, threshold=dev["threshold"]), "seconds": time.time() - t0}
    oof.to_pickle(OUT / f"{name}_dev.pkl")
    pred.to_pickle(OUT / f"{name}.pkl")
    (OUT / f"{name}.json").write_text(json.dumps(res, indent=1))
    print(name, "done", round(time.time() - t0), "s", flush=True)


def report():
    _, all_rows = replay.load("final")
    test = all_rows[all_rows["t"] >= "2024-01-01"]
    _, dev_rows = replay.load("dev")
    names = [n for n in SIMPLEST_FIRST + BASELINES if (OUT / f"{n}.json").exists()]
    res = {n: json.loads((OUT / f"{n}.json").read_text()) for n in names}
    cols = ["AP", "caught", "caught_3h", "precision", "err1", "err3", "err6", "err3_rising"]
    for part in ("dev", "exam"):
        print(part, "floods", res[names[0]][part]["floods"])
        print(pd.DataFrame({n: {c: res[n][part][c] for c in cols} for n in names}).T.round(3).to_string())
    entries = [n for n in SIMPLEST_FIRST if n in names]
    best = max(entries, key=lambda n: res[n]["exam"]["AP"])
    load = lambda n, tail="": pd.read_pickle(OUT / f"{n}{tail}.pkl")
    print("lead of", best, "on the exam, and the same comparison on 2015-2023 (90% intervals)")
    winner = best
    for n in entries:
        if n != best:
            d, lo, hi = replay.compare(test, load(best), load(n))
            dd = replay.compare(dev_rows, load(best, "_dev"), load(n, "_dev"), n=200)
            print(f"  over {n:20s} exam {d:+.3f} [{lo:+.3f}, {hi:+.3f}]   dev {dd[0]:+.3f} [{dd[1]:+.3f}, {dd[2]:+.3f}]")
            if lo <= 0 and entries.index(n) < entries.index(winner):
                winner = n
    print("highest AP:", best, "| winner under the rule:", winner)


if __name__ == "__main__":
    run(sys.argv[2]) if sys.argv[1] == "run" else report()
