"""Download National Weather Service airport rain forecasts (GFS MOS) from Iowa State's archive.

One slow request at a time: the archive refuses rapid ones. Finished files are kept.
"""
import io, sys, time
import pandas as pd
from fetch import RAW, LAST, get

STATIONS = "IAH HOU SGR DWH CXO LVJ".split()
SPANS = [("2015-01-01", "2018-01-01"), ("2018-01-01", "2021-01-01"), ("2021-01-01", "2024-01-01"), ("2024-01-01", f"{LAST + pd.Timedelta(days=1):%Y-%m-%d}")]
URL = "https://mesonet.agron.iastate.edu/cgi-bin/request/mos.py?model=GFS&format=csv"


def forecasts(station, start, end):
    text = get(f"{URL}&station=K{station}&sts={start}T00:00Z&ets={end}T00:00Z")
    if not text.startswith("runtime"):
        raise RuntimeError(text[:100])
    d = pd.read_csv(io.StringIO(text), usecols=["runtime", "ftime", "p06", "q06"], parse_dates=["runtime", "ftime"])
    return d.dropna(subset=["p06", "q06"], how="all").drop_duplicates(["runtime", "ftime"])


if __name__ == "__main__":
    failed = []
    for start, end in SPANS:
        for s in STATIONS:
            out = RAW / f"nws_{s}_{start[:4]}.pkl"
            if out.exists():
                continue
            try:
                d = forecasts(s, start, end)
                d.to_pickle(out)
                print(s, start, len(d), "rows", d["runtime"].nunique(), "runs", flush=True)
            except Exception as e:
                failed.append((s, start, str(e)[:100]))
                print("FAILED", failed[-1], flush=True)
            time.sleep(8)
    sys.exit(bool(failed))
