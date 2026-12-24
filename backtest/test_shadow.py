"""Checks on the combined rules. Run: .venv/bin/python test_shadow.py"""
import datetime as dt
import numpy as np, pandas as pd
import replay, shadow
from fetch import TARGETS
from shadow import AS_NOW, CAUTION, WARNING, combine, disagree

NOW = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)


def test_rules():
    for tier in ("SAFE", "LOW", "MEDIUM", "HIGH", "CRITICAL", None):
        assert combine(tier, "likely", 0.6) == combine(tier, "flooding", None) == WARNING
        assert combine(tier, None, None) == AS_NOW
    assert combine("HIGH", "calm", 0.04) == CAUTION and combine("HIGH", "calm", 0.05) == AS_NOW
    assert [combine(t, "calm", 0.01) for t in ("SAFE", "LOW", "MEDIUM", "CRITICAL", None)] == [AS_NOW] * 5


def test_disagree():
    assert disagree("SAFE", "likely") == "only_ours" and disagree("HIGH", "calm") == "only_genesis"
    assert disagree("HIGH", "likely") is disagree("LOW", "calm") is disagree(None, "likely") is disagree("HIGH", None) is None


def test_each_kind_of_sensor():
    t = pd.date_range("2026-01-01", periods=40, freq="15min")
    level = pd.DataFrame(5.0, index=t, columns=TARGETS)
    wet, over, silent, calm = TARGETS[:4]
    level[silent] = np.nan
    sites = pd.DataFrame({"name": TARGETS, "action": 9.0, "lat": 29.7, "lng": -95.4}, index=TARGETS)
    rows = pd.DataFrame({"site": [s for s in TARGETS if s not in (over, silent)], "level6": 6.0})
    rows["p_flood"] = np.where(rows["site"] == wet, 0.9, 0.01)
    theirs = {s: {"risk_tier": "HIGH", "current_level_ft": 5.0, "buffer_ft": 1.0} for s in TARGETS if s != wet}
    d = {l["site"]: l for l in shadow.compare(replay.History(level, None, None, sites), rows, theirs, 0.5, "v", NOW)}
    assert (d[wet]["ours"], d[wet]["genesis_tier"], d[wet]["combined"]) == ("likely", None, WARNING)
    assert (d[over]["ours"], d[over]["combined"]) == ("flooding", WARNING)
    assert (d[silent]["ours"], d[silent]["combined"]) == (None, AS_NOW)
    assert (d[calm]["ours"], d[calm]["combined"], d[calm]["disagree"]) == ("calm", CAUTION, "only_genesis")


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f(); print("ok", name)
