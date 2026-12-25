"""Checks on the web service. Run: python test_service.py"""
import importlib, json, socket, threading, time, urllib.error, urllib.request
from http.server import ThreadingHTTPServer

import numpy as np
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


SITE, OTHER = "08074000", "08074500"


def published(level, likely=(), whole=False):
    """What the service says about SITE, or the `whole` file. `level`: feet from action stage by hours ago; the gaps are filled from the older one.
    `likely`: hours ago at which the model predicts a flood at SITE, or its chance by hours ago."""
    chances = likely if isinstance(likely, dict) else dict.fromkeys(likely, 0.9)
    end = pd.Timestamp("2026-05-10 12:00")
    grid = pd.date_range(end - pd.Timedelta(days=2), end, freq="15min")
    sites = site_table()
    levels = pd.DataFrame(1.0, index=grid, columns=TARGETS + HELPERS)
    ago = (end - grid) / loop.HOUR
    for start, feet in sorted(level.items(), reverse=True):
        levels.loc[ago <= start, SITE] = None if feet is None else sites.loc[SITE, "action"] + feet
    history = replay.History(levels, pd.DataFrame(0.0, index=grid[::4], columns=AIRPORTS), pd.DataFrame(index=pd.DatetimeIndex([])), sites)

    def model(version, h, rows):
        assert (rows["now"] < rows["site"].map(sites["action"])).all()  # it was only trained below action stage
        p = ((end - rows["t"]) / loop.HOUR).map(chances).where(rows["site"] == SITE).fillna(0.0)
        return pd.DataFrame({"level1": 1.0, "level3": 1.0, "level6": 1.0, "p_flood": p}, index=rows.index)

    real = loop.live_history, loop.run_model
    loop.live_history, loop.run_model = lambda **k: history, model
    try:
        forecast = service.make_forecast()
    finally:
        loop.live_history, loop.run_model = real
    lines = {s["site"]: s for s in forecast["sensors"]}
    assert lines[OTHER]["ours"] == "calm" and len(lines) == len(TARGETS)
    return forecast if whole else lines[SITE]


def test_a_forecast_expires_after_two_hours():
    f = published({48: -5}, whole=True)
    assert pd.Timestamp(f["expires"]) - pd.Timestamp(f["made"]) == pd.Timedelta(hours=2)


def test_a_predicted_flood_stays_likely_once_it_arrives():
    s = published({48: -5, 1: 1}, likely=[1.25])
    assert (s["ours"], s["p_flood"], s["level6"]) == ("likely", None, None)  # the chance was of getting here
    assert published({48: -5, 1: 1}, likely=[4])["ours"] == "likely"  # calm just before it crossed


CUTOFF = loop.card(loop.champion())["threshold"]


def under(p):
    return float(np.nextafter(p, 0))


def test_two_levels_below_action_stage():
    for p, ours in ((0.0, "calm"), (under(CUTOFF), "calm"), (CUTOFF, "possible"), (0.4, "possible"),
                    (under(0.5), "possible"), (0.5, "likely"), (0.9, "likely")):
        s = published({48: -5}, likely={0: p})
        assert (s["ours"], s["p_flood"]) == (ours, round(p, 4)), p


def test_only_a_likely_flood_is_held():
    over = {48: -5, 1: 1}
    for before, ours in (({2: 0.5}, "likely"), ({2: float(np.nextafter(0.5, 0))}, "flooding"), ({2: CUTOFF}, "flooding"),
                         ({3: 0.4, 2: 0.6, 1.25: 0.4}, "likely"), ({3: 0.4, 1.25: 0.49}, "flooding"), ({6.25: 0.9, 2: 0.4}, "flooding")):
        assert published(over, likely=before)["ours"] == ours, before
        importlib.reload(service)  # a restart
        assert published(over, likely=before)["ours"] == ours, before


def test_the_logs_keep_one_cutoff():
    kept = []
    real, service.shadow.compare = service.shadow.compare, lambda *a: kept.append(real(*a)) or [dict(l) for l in kept[-1]]
    try:
        assert published({48: -5}, likely={0: 0.4})["ours"] == "possible"
        assert published({48: -5}, likely={0.25: 0.6, 0: 0.4})["ours"] == "likely"
    finally:
        service.shadow.compare = real
    assert [{l["site"]: (l["ours"], l["p_flood"]) for l in k}[SITE] for k in kept] == [("likely", 0.4)] * 2


def test_the_hold_ends_after_six_hours():
    assert published({48: -5, 5.5: 1}, likely=[5.75])["ours"] == "likely"
    assert published({48: -5, 5.75: 1}, likely=[6])["ours"] == "likely"
    assert published({48: -5, 6: 1}, likely=[6.25])["ours"] == "flooding"


def test_high_water_nobody_predicted_is_not_held():
    assert published({48: 1})["ours"] == "flooding"
    assert published({48: -5, 1: 1})["ours"] == "flooding"


def test_no_hold_below_action_stage():
    assert published({48: -5}, likely=[1])["ours"] == "calm"
    assert published({48: -5, 3: 1, 1: -1}, likely=[4])["ours"] == "calm"


def lasting(chances):
    """A chance for every reading, given by hours ago; the gaps are filled from the older one, as in `published`."""
    return {a / 4: next((chances[c] for c in sorted(chances) if c >= a / 4), 0.0) for a in range(8 * 4)}


def test_likely_starts_at_half():
    for chances, ours in (({3: 0.4}, "possible"), ({3: 0.4, 0: under(0.5)}, "possible"), ({3: 0.4, 0: 0.5}, "likely"), ({0: 0.5}, "likely")):
        assert published({48: -5}, likely=lasting(chances))["ours"] == ours, chances


def test_likely_stays_until_the_chance_is_under_the_cutoff():
    for chances, ours in (({1: 0.5, 0.75: under(0.5)}, "likely"), ({1: 0.6, 0.75: CUTOFF}, "likely"), ({1: 0.6, 0: under(CUTOFF)}, "calm"),
                          ({2: 0.6, 1: 0.1, 0.75: 0.49}, "possible"),  # it ended, so it takes 0.5 to start again
                          ({2: 0.6, 1: 0.1, 0.5: 0.5, 0.25: 0.4}, "likely")):
        s = published({48: -5}, likely=lasting(chances))
        assert s["ours"] == ours, chances
        assert s["p_flood"] == round(lasting(chances)[0], 4)  # today's chance, not the one that started it


def test_a_chance_hovering_near_half_does_not_flip():
    hover = {2: 0.55, 1.75: 0.45, 1.5: 0.52, 1.25: 0.38, 1: 0.49, 0.75: 0.51, 0.5: 0.44, 0.25: 0.5, 0: 0.47}
    for shift in range(9):  # the same storm, seen at each reading in turn
        seen = {(a - shift / 4): p for a, p in hover.items() if a >= shift / 4}
        assert published({48: -5}, likely=seen)["ours"] == "likely", shift


def test_a_restart_does_not_end_likely_below_action_stage():
    chances = lasting({3: 0.6, 2.75: 0.4})
    before = published({48: -5}, likely=chances)
    importlib.reload(service)
    assert published({48: -5}, likely=chances) == before and before["ours"] == "likely"


def test_likely_without_a_new_half_ends_after_six_hours():
    assert published({48: -5}, likely=lasting({6: 0.5, 5.75: 0.4}))["ours"] == "likely"
    assert published({48: -5}, likely=lasting({6.25: 0.5, 6: 0.4}))["ours"] == "possible"


def test_missing_readings_below_action_stage():
    chances = lasting({4: 0.6, 3.75: 0.4})
    assert published({48: -5, 3.5: None, 1: -5}, likely=chances)["ours"] == "likely"  # a gap says nothing, so it ends nothing
    assert published({48: -5, 1: None}, likely=chances)["ours"] == "likely"  # last reading over an hour old
    assert published({48: -5, 2: None}, likely=chances)["ours"] is None  # silent for over 2 hours
    assert published({48: -5, 4: None, 3.75: -5}, likely=chances)["ours"] == "possible"  # never saw the reading that started it
    old = lasting({7: 0.6, 6.75: 0.4})
    assert published({48: -5, 1: None}, likely=old)["ours"] == "likely"  # 6 hours back from the last reading, not from now
    assert published({48: -5}, likely=old)["ours"] == "possible"


def test_water_dipping_back_under_action_stage():
    for before, ours in (({2.25: 0.6, 0.75: 0.4}, "likely"), ({2.25: 0.6, 0.75: 0.2}, "calm"), ({2.25: 0.49, 0.75: 0.4}, "possible"),
                         ({2.5: 0.6, 2.25: 0.2, 0.75: 0.4}, "likely")):  # over the line the hold shows "likely" again
        assert published({48: -5, 2: 1, 0.75: -1}, likely=lasting(before))["ours"] == ours, before


def test_every_sensor_silent_is_no_forecast():
    grid = pd.date_range("2026-05-01", periods=300, freq="15min")
    level = pd.DataFrame(1.0, index=grid, columns=TARGETS + HELPERS)
    level.iloc[-12:] = np.nan
    rain = pd.DataFrame(0.0, index=grid[::4], columns=AIRPORTS)
    real, loop.live_history = loop.live_history, lambda **k: replay.History(level, rain, pd.DataFrame(index=pd.DatetimeIndex([])), site_table())
    try:
        service.make_forecast()
        assert False
    except RuntimeError as e:
        assert "no sensor" in str(e)
    finally:
        loop.live_history = real


def test_a_dip_and_return():
    dip = {48: -5, 5: 1, 3: -1, 1: 1}
    assert published(dip, likely=[5.25])["ours"] == "likely"
    assert published({48: -5, 9: 1, 3: -1, 1: 1}, likely=[9.25])["ours"] == "flooding"
    assert published({48: -5, 9: 1, 3: -1, 1: 1}, likely=[9.25, 2])["ours"] == "likely"  # predicted again in the dip


def test_missing_readings():
    assert published({48: -5, 4: None, 2: 1}, likely=[4.25])["ours"] == "likely"
    assert published({48: -5, 7: None, 2: 1}, likely=[7.25])["ours"] == "flooding"  # nothing to predict from in the last 6 hours
    assert published({48: -5, 3: 1, 1: None}, likely=[3.25])["ours"] == "likely"  # last reading over the line, an hour old
    assert published({48: -5, 3: 1, 2: None}, likely=[3.25])["ours"] is None  # silent for over 2 hours
    assert published({48: -5, 6.25: 1, 1: None}, likely=[6.5])["ours"] == "flooding"  # over the line the 6 hours run back from now


def test_a_restart_does_not_end_the_hold():
    before = published({48: -5, 2: 1}, likely=[2.25])
    importlib.reload(service)
    assert published({48: -5, 2: 1}, likely=[2.25]) == before and before["ours"] == "likely"


def rain_inputs(at, rain):
    """The champion's 1-hour and 3-hour rain inputs for one sensor at `at`, given inches by the hour's end."""
    t = pd.Timestamp(f"2026-05-10 {at}")
    grid = pd.date_range(t - pd.Timedelta(days=2), t, freq="15min")
    hours = pd.date_range("2026-05-02", "2026-05-10 14:00", freq="h")
    fell = pd.Series(0.0, index=hours)
    for hour, inches in rain.items():
        fell[pd.Timestamp(f"2026-05-10 {hour}")] = inches
    level = pd.DataFrame(1.0, index=grid, columns=TARGETS + HELPERS)
    history = replay.History(level, pd.DataFrame({a: fell for a in AIRPORTS}), pd.DataFrame(index=hours), site_table())
    X = loop.load_model(loop.champion())._inputs(history, pd.DataFrame({"site": [SITE], "t": [t], "now": [1.0]}))
    return X[[c for c in X if c.startswith("r_")]].iloc[0]


def test_rain_comes_from_the_last_full_hour():
    rain = {"11:00": 0.25, "12:00": 0.5, "13:00": 9}  # 13:00 is still falling at every reading below
    for at in ("12:00", "12:15", "12:30", "12:45"):
        r = rain_inputs(at, rain)
        assert r.notna().all() and np.isclose(r["r_near1"], 0.5) and np.isclose(r["r_near3"], 0.75), at
    assert np.isclose(rain_inputs("13:00", rain)["r_near1"], 9)  # over, so it counts


def test_later_rain_changes_nothing():
    for at in ("12:00", "12:15", "12:30", "12:45"):
        assert rain_inputs(at, {"12:00": 0.5}).equals(rain_inputs(at, {"12:00": 0.5, "13:00": 9, "14:00": 9})), at


def test_a_missing_hour_is_not_dry_and_not_replaced():
    for at in ("12:00", "12:15", "12:30", "12:45"):
        r = rain_inputs(at, {"11:00": 0.25, "12:00": None})
        assert np.isnan(r["r_near1"]) and np.isclose(r["r_near3"], 0.25), at  # nothing about the last hour, the 3 hours still known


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


def test_idle_connections_are_closed():
    w = World()
    w.keeper.refresh_if_due()
    Handler = service.handler(w.keeper)
    assert Handler.timeout == 10
    Handler.timeout = 3  # long enough that a slow build machine opens all 20 before the first is closed
    # Linux drops connections over the default queue of 5 and retries them a second later
    Server = type("Server", (ThreadingHTTPServer,), {"request_queue_size": 50})
    server = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    before = threading.active_count()
    idle = [socket.create_connection(server.server_address, timeout=15) for _ in range(20)]
    idle[0].sendall(b"GET /latest.json HTTP/1.1\r\n")  # started asking, never finished
    assert urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}/latest.json", timeout=5).status == 200
    assert threading.active_count() >= before + 20
    assert all(s.recv(1) == b"" for s in idle)  # closed by the server, not by our own 15 seconds
    for s in idle:
        s.close()
    end = time.time() + 5
    while threading.active_count() > before and time.time() < end:
        time.sleep(0.05)
    assert threading.active_count() <= before
    server.shutdown()


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_") and callable(f):
            f(); print("ok", name)
