"""Checks on forecast timing. Run: .venv/bin/python test_nws.py"""
import numpy as np, pandas as pd
from nws_rain import Forecasts

R = pd.Timestamp("2020-01-01 00:00")
H = pd.Timedelta(hours=1)


def table(runs):
    """Each run forecasts 1.5 in for hours 7-12 after it and nothing for 13-24, unless told otherwise."""
    return pd.DataFrame([dict(runtime=r, ftime=r + l * H, p06=p, q06=q) for r, vals in runs.items() for l, p, q in vals])


def test_hours_line_up():
    f = Forecasts({"IAH": table({R: [(12, 90, 5), (18, 10, 0), (24, 10, 0)]})})
    inches, chance = f.window([R + 6 * H, R + 9 * H], 1, 6)
    assert np.allclose(inches[:, 0], [1.5, 0.75]) and np.allclose(chance[:, 0], [90, 50])


def test_a_run_is_not_used_before_it_is_published():
    old, new = [(12, 0, 0), (18, 0, 0), (24, 0, 0)], [(12, 100, 5), (18, 100, 5), (24, 100, 5)]
    f = Forecasts({"IAH": table({R: old, R + 6 * H: new})})
    c = f.window([R + 11 * H, R + 12 * H], 1, 6)[1][:, 0]
    assert c.tolist() == [0, 100]


def test_missing_run_falls_back():
    f = Forecasts({"IAH": table({R: [(12, 5, 0), (18, 60, 2), (24, 60, 2)], R + 18 * H: [(12, 1, 0)]})})
    assert f.window([R + 12 * H], 1, 6)[1][0, 0] == 60


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f(); print("ok", name)
