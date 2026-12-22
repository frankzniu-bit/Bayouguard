"""Download the replay's raw data into data/raw (free, keyless sources).

Water level  USGS instantaneous values, 15-minute, feet
Rain so far  airport weather stations via Iowa State's archive, hourly
Rain ahead   Open-Meteo's forecast as issued one day earlier (nothing newer)

Finished files are kept, so a rerun only fetches what is missing.
"""
import gzip, io, json, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pandas as pd

RAW = Path(__file__).parent / "data" / "raw"
YEARS = range(2015, 2027)
LAST = pd.Timestamp("2026-12-20")
# Sensors with an official NWS flood stage: the ones we forecast.
TARGETS = "08068325 08068720 08068800 08069000 08072730 08072760 08073600 08073700 08074000 08074500 08074810 08075000 08075500 08075900 08076000 08076700 08076997".split()
# Nearby and upstream sensors, as inputs only.
HELPERS = "08068740 08068780 08068900 08074020 08074150 08074250 08074540 08074760 08074800 08075400 08075780 08076180 08076500".split()
AIRPORTS = "IAH HOU SGR DWH MCJ LVJ CXO".split()  # EFD and TME report no rain amounts


def get(url, tries=4):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "research-client", "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=90) as r:
                b = r.read()
                return (gzip.decompress(b) if r.headers.get("Content-Encoding") == "gzip" else b).decode()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return ""
            if i == tries - 1:
                raise
        except Exception:
            if i == tries - 1:
                raise
        time.sleep(3 * 2**i)


def level(site, year):
    out = RAW / f"level_{site}_{year}.pkl"
    if out.exists():
        return
    end = min(pd.Timestamp(year, 12, 31), LAST)
    text = get(f"https://waterservices.usgs.gov/nwis/iv/?format=rdb&sites={site}&parameterCd=00065&startDT={year}-01-01T00:00Z&endDT={end:%Y-%m-%d}T23:59Z")
    rows = [l for l in text.splitlines() if l and not l.startswith("#")]
    if len(rows) < 3:
        pd.Series(dtype=float).to_pickle(out)
        return
    df = pd.read_csv(io.StringIO("\n".join([rows[0]] + rows[2:])), sep="\t", dtype=str)
    col = next(c for c in df if c.endswith("_00065"))
    zone = df["tz_cd"].map({"CST": 6, "CDT": 5, "UTC": 0, "GMT": 0})
    t = pd.to_datetime(df["datetime"]) + pd.to_timedelta(zone, unit="h")
    s = pd.Series(pd.to_numeric(df[col], errors="coerce").values, index=t).dropna()
    s[~s.index.duplicated()].sort_index().to_pickle(out)


def rain(station, year):
    out = RAW / f"rain_{station}_{year}.pkl"
    if out.exists():
        return
    q = urllib.parse.urlencode(dict(station=station, data="p01i", year1=year, month1=1, day1=1, year2=year + 1, month2=1, day2=1, tz="Etc/UTC", format="onlycomma", missing="empty", trace="0.0001"))
    df = pd.read_csv(io.StringIO(get("https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?" + q)))
    s = pd.Series(pd.to_numeric(df["p01i"], errors="coerce").values, index=pd.to_datetime(df["valid"])).dropna()
    # p01i is the running total since the top of the hour, so the hour's rain is its maximum.
    # Label it by the hour's END: it is only known then.
    s = s.groupby(s.index.ceil("h")).max()
    s.to_pickle(out)


def forecast():
    out = RAW / "forecast_day1.pkl"
    if out.exists():
        return
    points = {"west": (29.78, -95.65), "center": (29.76, -95.40), "north": (30.0, -95.5), "south": (29.62, -95.35), "northeast": (29.95, -95.25)}
    parts = {}
    for name, (lat, lng) in points.items():
        d = json.loads(get(f"https://previous-runs-api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lng}&start_date=2021-03-24&end_date={LAST:%Y-%m-%d}&hourly=precipitation_previous_day1&models=gfs_seamless&precipitation_unit=inch"))["hourly"]
        parts[name] = pd.Series(d["precipitation_previous_day1"], index=pd.to_datetime(d["time"]), dtype=float)
        time.sleep(2)
    pd.DataFrame(parts).to_pickle(out)


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    fails = []

    def run(job):
        try:
            job[0](*job[1:])
        except Exception as e:
            fails.append((job[0].__name__, job[1:], str(e)[:120]))

    with ThreadPoolExecutor(6) as a, ThreadPoolExecutor(2) as b, ThreadPoolExecutor(1) as c:
        for y in YEARS:
            for s in TARGETS + HELPERS:
                a.submit(run, (level, s, y))
            for s in AIRPORTS:
                b.submit(run, (rain, s, y))
        c.submit(run, (forecast,))
    print("files", len(list(RAW.iterdir())), "failed", len(fails), *fails[:15], sep="\n")
    sys.exit(bool(fails))


if __name__ == "__main__":
    main()
