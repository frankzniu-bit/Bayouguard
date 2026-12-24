"""Checks on the web service. Run: python test_service.py"""
import json, threading, time, urllib.error, urllib.request
from http.server import ThreadingHTTPServer

import pandas as pd

import loop, replay, service
from build import site_table
from fetch import AIRPORTS, HELPERS, TARGETS

GOOD = {"made": "a", "expires": "b", "status": "live", "sensors": []}


class World:
    def __init__(self):
        self.now, self.calls, self.fail, self.wait = 0.0, 0, False, 0
        self.keeper = service.Keeper(self.make, lambda: self.now)

    def make(self):
        self.calls += 1
        time.sleep(self.wait)
        if self.fail:
            raise OSError("source down")
        return {**GOOD, "made": str(self.calls)}


def test_makes_one_only_when_due():
    w = World()
    w.keeper.refresh_if_due(); w.keeper.refresh_if_due()
    assert w.calls == 1
    w.now = service.REFRESH - 1; w.keeper.refresh_if_due()
    assert w.calls == 1
    w.now = service.REFRESH; w.keeper.refresh_if_due()
    assert w.calls == 2 and w.keeper.latest["made"] == "2"


def test_still_answers_when_every_sensor_is_flooding():
    grid = pd.date_range("2026-05-01", periods=900, freq="15min")
    sites = site_table()
    level = pd.DataFrame({s: float(sites.loc[s, "action"]) + 1 if s in TARGETS else 1.0 for s in TARGETS + HELPERS}, index=grid)
    rain = pd.DataFrame(0.0, index=pd.date_range(grid[0], grid[-1], freq="h"), columns=AIRPORTS)
    real, loop.live_history = loop.live_history, lambda **k: replay.History(level, rain, pd.DataFrame(index=pd.DatetimeIndex([])), sites)
    try:
        sensors = service.make_forecast()["sensors"]
    finally:
        loop.live_history = real
    assert len(sensors) == len(TARGETS) and {s["ours"] for s in sensors} == {"flooding"}


def test_failure_keeps_the_old_one_and_retries_soon():
    w = World()
    w.keeper.refresh_if_due()
    w.fail, w.now = True, service.REFRESH
    w.keeper.refresh_if_due(); w.keeper.refresh_if_due()
    assert w.calls == 2 and w.keeper.latest["made"] == "1"
    w.fail, w.now = False, w.now + service.RETRY
    w.keeper.refresh_if_due()
    assert w.keeper.latest["made"] == "3"


def test_visits_answer_at_once_and_share_one_forecast():
    w = World()
    w.wait = 0.5
    server = ThreadingHTTPServer(("127.0.0.1", 0), service.handler(w.keeper))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"

    def get(path, method="GET"):
        try:
            r = urllib.request.urlopen(urllib.request.Request(url + path, method=method), timeout=5)
            return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    t = time.time()
    assert [get("/latest.json")[0] for _ in range(5)] == [503] * 5 and get("/health")[0] == 200
    assert time.time() - t < 0.4
    time.sleep(0.7)
    code, body = get("/latest.json?x=1")
    assert code == 200 and json.loads(body)["status"] == "live" and w.calls == 1
    assert get("/latest.json", "HEAD") == (200, b"") and get("/../loop.py")[0] == 404
    server.shutdown()


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f(); print("ok", name)
