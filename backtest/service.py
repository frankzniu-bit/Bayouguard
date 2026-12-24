"""The forecast as a small web service, for a host that sleeps when nobody visits.

  python service.py        serves on $PORT (default 8000)

GET /latest.json  the last good forecast at once; 503 until there is one
GET /health       how old it is

There is no schedule inside: any visit starts a new forecast in the background once the
last is REFRESH old. If the data sources fail, the old forecast stays until it expires,
and the app then ignores it by itself.
"""
import datetime as dt
import json, os, threading, time, traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import loop, shadow

REFRESH, RETRY = 20 * 60, 2 * 60
FIELDS = ("site", "name", "lat", "lng", "t", "now", "ours", "p_flood", "level6", "model")


def make_forecast():
    made = dt.datetime.now(dt.timezone.utc)
    version = loop.champion()
    h = loop.live_history(level_days=loop.FORECAST_LEVEL_DAYS)
    rows, _, _ = loop.current_rows(h)
    lines = shadow.compare(h, rows.join(loop.run_model(version, h, rows)), {}, loop.card(version)["threshold"], version, made)
    if not any(l["ours"] for l in lines):
        raise RuntimeError("no sensor has a recent reading")
    return {"made": made.isoformat(timespec="seconds"), "expires": (made + shadow.EXPIRES).isoformat(timespec="seconds"),
            "status": "live", "sensors": [{k: l[k] for k in FIELDS} for l in lines]}


class Keeper:
    """Holds the last good forecast and makes a new one when it is due, one at a time."""

    def __init__(self, make=make_forecast, clock=time.monotonic):
        self.make, self.clock = make, clock
        self.latest, self.made_at, self.tried_at = None, None, None
        self.lock = threading.Lock()

    def due(self):
        now = self.clock()
        return (self.made_at is None or now - self.made_at >= REFRESH) and (self.tried_at is None or now - self.tried_at >= RETRY)

    def refresh_if_due(self):
        if not self.lock.acquire(blocking=False):
            return
        try:
            if self.due():
                self.tried_at = self.clock()
                self.latest, self.made_at = self.make(), self.tried_at
                print("forecast made", self.latest["made"], flush=True)
        except Exception:
            traceback.print_exc()
        finally:
            self.lock.release()

    def visit(self):
        threading.Thread(target=self.refresh_if_due, daemon=True).start()
        return self.latest


def handler(keeper):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = self.path.split("?")[0]
            latest = keeper.visit()
            if path == "/latest.json":
                self.answer(200 if latest else 503, latest or {"error": "no forecast yet"})
            elif path in ("/", "/health"):
                self.answer(200, {"ok": True, "made": latest and latest["made"], "expires": latest and latest["expires"]})
            else:
                self.answer(404, {"error": "not found"})

        do_HEAD = do_GET

        def answer(self, code, body):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def log_message(self, *args):
            pass

    return Handler


if __name__ == "__main__":
    keeper = Keeper()
    keeper.visit()
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", 8000))), handler(keeper)).serve_forever()
