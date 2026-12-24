"""Random forest on the sensor's own past levels, measured from its action stage and its normal level."""
from own_history_forest_lib import Forest

LEAN = ["gap", "above", "depth", "filled", "reach", "reach3", "rise_0.25h", "rise_0.5h", "rise_1h", "rise_2h",
        "rise_3h", "rise_6h", "rise_12h", "accel", "steepest", "week_mean"]


class Entry(Forest):
    def __init__(self):
        super().__init__(trees=200, only=LEAN)
