"""Checks on the referee itself. Run: .venv/bin/python test_replay.py"""
import numpy as np, pandas as pd
import replay
from build import clean, rows_for

T0 = pd.Timestamp("2020-01-01")


def flood_level():
    """Flat at 10 ft, rising 1 ft/h from hour 12, reaching 20 ft at hour 22."""
    t = pd.date_range(T0, periods=4 * 48, freq="15min")
    h = np.arange(len(t)) / 4
    return pd.DataFrame({"A": 10 + np.clip(h - 12, 0, 12)}, index=t)


def test_labels():
    r = rows_for("A", flood_level(), 20, 0).set_index("t")
    hour = lambda n: r.loc[T0 + pd.Timedelta(hours=n)]
    assert hour(16)["flood6"] and hour(21)["flood6"] and not hour(15)["flood6"]
    assert hour(14)["now"] == 12 and hour(14)["y3"] == 15
    assert T0 + pd.Timedelta(hours=22) not in r.index, "already at action stage: nothing left to warn about"


def test_lead_time():
    rows = rows_for("A", flood_level(), 20, 0)
    late = rows["t"] >= T0 + pd.Timedelta(hours=20)
    out = pd.DataFrame({"level1": 0.0, "level3": 0.0, "level6": 0.0, "p_flood": late.astype(float)}, index=rows.index)
    s = replay.score(rows, out, threshold=0.5)
    assert s["floods"] == 1 and s["caught"] == 1 and s["caught_3h"] == 0, s
    out["p_flood"] = (rows["t"] >= T0 + pd.Timedelta(hours=19)).astype(float)
    assert replay.score(rows, out, threshold=0.5)["caught_3h"] == 1


def test_bobbing_over_the_line_is_one_flood():
    level = flood_level()
    level.iloc[4 * 24 : 4 * 26] = 19.5  # dips below 20 ft for two hours, then back over
    rows = rows_for("A", level, 20, 0)
    assert replay.floods(rows).nunique() == 1 and rows["flood6"].sum() > rows["fresh"].sum()


def test_fit_cannot_see_test_years():
    h = replay.History(*[flood_level()] * 3, None).without((2020,))
    assert h.level.isna().all().all()


def test_clean_drops_only_lone_spikes():
    t = pd.date_range(T0, periods=6, freq="15min")
    assert len(clean(pd.Series([5, 5, 25, 5, 5, 5.0], t))) == 5
    assert len(clean(pd.Series([5, 5, 12, 19, 25, 26.0], t))) == 6, "a fast real rise must survive"


class Cheat:
    def fit(self, history, rows): pass
    def predict(self, history, rows):
        ix = pd.MultiIndex.from_arrays([rows["t"] + pd.Timedelta(hours=3), rows["site"]])
        x = history.level.stack().reindex(ix).fillna(0).values
        return pd.DataFrame({"level1": x, "level3": x, "level6": x, "p_flood": 0.5}, index=rows.index)


def test_cheater_is_caught():
    level = flood_level()
    rows = rows_for("A", level, 20, 0)
    h = replay.History(level, pd.DataFrame(index=level.index), pd.DataFrame(index=level.index), pd.DataFrame({"action": [20]}, index=["A"]))
    try:
        replay.check_no_future(Cheat(), h, rows)
    except ValueError as e:
        assert "LEAK" in str(e)
    else:
        raise AssertionError("cheater passed")


def test_weeks_separate_storms():
    rows = pd.DataFrame({"t": pd.to_datetime(["2015-05-25 20:00", "2015-05-26 03:00", "2015-06-16 12:00"])})
    w = replay.weeks(rows)
    assert w[0] == w[1] != w[2]


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f(); print("ok", name)
