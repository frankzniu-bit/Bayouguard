"""Checks on the explanations. Run: .venv/bin/python test_loop.py"""
import json
import numpy as np, pandas as pd
import loop, replay
from build import rows_for
from test_replay import T0, flood_level

SITES = pd.DataFrame({"name": ["A"], "action": [20.0]}, index=["A"])
CARD = {"threshold": 0.5, "twin_threshold": 0.5}


def case(warn_model, warn_twin, level=None):
    """Alerts start this many hours before the flood; None = never."""
    level = flood_level() if level is None else level
    rows = rows_for("A", level, 20, 0)
    reach = T0 + pd.Timedelta(hours=22)
    p = lambda n: pd.DataFrame({"p_flood": 0.0 if n is None else (rows["t"] >= reach - pd.Timedelta(hours=n)).astype(float)}, index=rows.index)
    f = loop.explain_floods(replay.History(level, None, None, SITES), rows, p(warn_model), p(warn_twin), CARD)
    assert len(f) == 1
    return f.iloc[0]


def test_causes():
    assert case(4, 4)["why"] == "good warning"
    assert case(None, 5)["why"] == "rain we couldn't see"
    assert case(1, 5)["why"] == "rain we couldn't see"
    assert case(1, 1)["why"] == "model"
    assert case(None, None)["why"] == "model"


def test_brush_is_not_blamed_on_the_model():
    assert case(None, None, flood_level().clip(upper=20.1))["why"] == "barely crossed"


def test_sensor_gap():
    level = flood_level()
    level[T0 + pd.Timedelta(hours=16, minutes=15) : T0 + pd.Timedelta(hours=18, minutes=45)] = np.nan
    assert case(None, None, level)["why"] == "sensor gap"


def test_false_alarm_causes():
    level = flood_level().clip(upper=19.5)
    rows = rows_for("A", level, 20, 0)
    on = pd.DataFrame({"p_flood": (rows["t"] == T0 + pd.Timedelta(hours=18)).astype(float)}, index=rows.index)
    why = lambda lv, twin: loop.explain_alarms(replay.History(lv, None, None, SITES), rows, on, twin, CARD)["why"].tolist()
    assert why(level, on) == ["close call (within 1 ft)"]
    low = flood_level().clip(upper=17)
    assert why(low, on * 0) == ["rain stopped"] and why(low, on) == ["model"]


def test_live_rain_is_labeled_by_the_hour_it_ends():
    top = pd.Timestamp.now("UTC").tz_localize(None).floor("h") - pd.Timedelta(hours=3)
    at = lambda minutes: (top + pd.Timedelta(minutes=minutes)).strftime("%Y-%m-%d %H:%M")
    airport = loop.AIRPORTS[0]
    rows = [(-7, 0.1), (0, 0.2), (1, 0.3), (53, 0.5), (113, "")]  # minutes from `top`, inches so far that hour
    sent = "station,valid,p01i\n" + "".join(f"{airport},{at(m)},{inches}\n" for m, inches in rows)
    real, loop.get = loop.get, lambda url: json.dumps({"value": {"timeSeries": []}}) if "usgs" in url else sent
    try:
        rain = loop.live_history(level_days=2).rain[airport]
    finally:
        loop.get = real
    hour = pd.Timedelta(hours=1)
    assert rain[top] == 0.2 and rain[top + hour] == 0.5
    assert np.isnan(rain[top - hour]) and np.isnan(rain[top + 2 * hour])


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f(); print("ok", name)
