"""Not a new variant: the final entry with eight other seeds, to see how much results move."""
import sys
from pathlib import Path
HERE = Path(__file__).parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
import pandas as pd, replay
from entry import Entry
Entry.first_seed = 100
history, rows = replay.load("dev")
out = replay.cross_validate(Entry, history, rows, leak_check=False)
print({k: round(v, 3) for k, v in replay.score(rows, out).items()})
out.to_pickle(HERE / "neural_curve_seeds100.pkl")
