"""Shadow run: our forecast checks Genesis's live risk level. Users see none of this.

  shadow.py run      once an hour: forecast, compare, write shadow/latest.json, add to the log
  shadow.py grade    6+ hours later: who was right when the two disagreed

latest.json is what the app would read one day. It says when it expires, so if this
job stops, the app can tell and go back to Genesis's result alone.
"""
import datetime as dt
import json, os, sys
from pathlib import Path

import numpy as np
import pandas as pd

import loop
from fetch import TARGETS, get

OUT = Path(__file__).parent / "shadow"
BACKEND = "https://bayouguard-backend-qibd.onrender.com"
SAME_SPOT_KM = 0.3
EXPIRES = dt.timedelta(hours=2)
SURE = 0.05  # calm softens HIGH only under this chance; same as MAX_CALM_CHANCE in the app
WARNING, CAUTION, AS_NOW = "FLOOD_WARNING", "HIGH_WATER_CAUTION", "GENESIS_AS_NOW"


def combine(tier, ours, chance):
    """tier: Genesis's level or None. ours: "likely", "calm", "flooding" (already at action stage) or None.

    Ours can raise the alarm alone. It can soften HIGH to caution, never to safe,
    and it cannot soften CRITICAL, which means the water is already at flood level.
    The app also needs every other source to be quiet before it softens; this log doesn't check that.
    """
    if ours in ("likely", "flooding"):
        return WARNING
    if tier == "HIGH" and ours == "calm" and chance < SURE:
        return CAUTION
    return AS_NOW


def disagree(tier, ours):
    """Which one is alone in raising the alarm, if either."""
    if tier is None or ours is None:
        return None
    high, wet = tier in ("HIGH", "CRITICAL"), ours != "calm"
    return None if high == wet else "only_genesis" if high else "only_ours"


def genesis(sites):
    """Genesis's entry for each of our sensors, matched by position."""
    try:
        g = pd.DataFrame(json.loads(get(f"{BACKEND}/gauges", tries=2))["gauges"])
    except Exception as e:
        print("Genesis's backend did not answer:", str(e)[:100])
        return {}
    found = {}
    for site in TARGETS:
        km = np.hypot((g["latitude"] - sites.loc[site, "lat"]) * 111, (g["longitude"] - sites.loc[site, "lng"]) * 96)
        if km.min() <= SAME_SPOT_KM:
            found[site] = g.loc[km.idxmin()]
    return found


def compare(history, forecast, theirs, threshold, version, made):
    forecast = forecast.set_index("site")
    end = history.level.index[-1]
    lines = []
    for site in TARGETS:
        seen = history.level[site][end - loop.OLDEST :].dropna()
        f = forecast.loc[site] if site in forecast.index else None
        g = theirs.get(site)
        if f is not None:
            ours = "likely" if f["p_flood"] >= threshold else "calm"
        else:
            ours = "flooding" if len(seen) else None  # record() skips a sensor only if silent or already over
        tier = None if g is None else g["risk_tier"]
        num = lambda x, n=2: None if x is None or pd.isna(x) else round(float(x), n)
        lines.append({"made": made.isoformat(timespec="seconds"), "t": seen.index[-1].isoformat() if len(seen) else None, "site": site,
                      "name": history.sites.loc[site, "name"],
                      "lat": float(history.sites.loc[site, "lat"]), "lng": float(history.sites.loc[site, "lng"]), "now": num(seen.iloc[-1]) if len(seen) else None,
                      "genesis_tier": tier, "genesis_level": None if g is None else num(g["current_level_ft"]),
                      "genesis_room": None if g is None else num(g["buffer_ft"]),
                      "ours": ours, "p_flood": None if f is None else num(f["p_flood"], 4), "level6": None if f is None else num(f["level6"]),
                      "model": version, "combined": combine(tier, ours, None if f is None else f["p_flood"]), "disagree": disagree(tier, ours)})
    return lines


def run():
    made = dt.datetime.now(dt.timezone.utc)
    history, forecast = loop.record()
    version = loop.champion()
    lines = compare(history, forecast, genesis(history.sites), loop.card(version)["threshold"], version, made)
    OUT.mkdir(exist_ok=True)
    with open(OUT / f"{made:%Y-%m}.jsonl", "a") as f:
        f.writelines(json.dumps(l) + "\n" for l in lines)
    draft = OUT / "latest.json.tmp"  # swapped in whole, so a reader never sees half a file
    draft.write_text(json.dumps({"made": made.isoformat(timespec="seconds"), "expires": (made + EXPIRES).isoformat(timespec="seconds"),
                                 "status": "shadow: not for users", "sensors": lines}, indent=1))
    os.replace(draft, OUT / "latest.json")
    d = pd.DataFrame(lines)
    print("\ncompared", int((d["genesis_tier"].notna() & d["ours"].notna()).sum()), "of", len(d), "sensors | disagreements:", int(d["disagree"].notna().sum()))
    print(d["combined"].value_counts().to_string())
    gap = (d["now"] - d["genesis_level"]).abs()
    if (gap > 1).any():
        print("the two read different water levels (over 1 ft apart):\n" + d[gap > 1][["name", "now", "genesis_level"]].to_string(index=False))


def grade():
    d = loop.outcomes(OUT)
    if d is None:
        return
    d = d[(d["ours"] != "flooding") & d["genesis_tier"].notna()]  # already over the line: nothing left to forecast
    d = d.assign(hour=d["t"].dt.floor("h")).drop_duplicates(["site", "hour"])
    alarm = {"Genesis": d["genesis_tier"].isin(["HIGH", "CRITICAL"]), "ours": d["ours"] == "likely", "combined": d["combined"] == WARNING}
    print(f"{len(d)} sensor-hours graded, {int(d['flooded'].sum())} followed by a flood within 6 hours")
    print(pd.DataFrame({n: {"alarms right": int((a & d["flooded"]).sum()), "alarms wrong": int((a & ~d["flooded"]).sum()),
                            "floods without alarm": int((~a & d["flooded"]).sum())} for n, a in alarm.items()}).to_string())
    for who in ("only_ours", "only_genesis"):
        k = d["disagree"] == who
        print(f"{who} raised the alarm: {int(k.sum())} sensor-hours, flood followed in {int((k & d['flooded']).sum())}")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("run", "grade"):
        raise SystemExit(__doc__)
    {"run": run, "grade": grade}[sys.argv[1]]()
