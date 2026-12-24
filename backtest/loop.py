"""BayouGuard's storm loop: predict, record, grade, explain, improve.

  loop.py record                 predict every sensor now and add it to the ledger
  loop.py grade                  grade ledger predictions whose 6 hours are up
  loop.py storm FROM TO          grade and explain one past storm (dates, UTC)
  loop.py audit                  why every past flood was caught, late or missed
  loop.py improve NAME           test entries/NAME against the champion
  loop.py train YEAR             train the champion's recipe on data through YEAR
  loop.py challenge VERSION      record this version next to the champion ("none" stops)
  loop.py approve VERSION        a person makes a trained version the champion

Nothing here promotes a model by itself. That is deliberate: there are few big
storms, and a model that chases the last one can get worse at the next.
"""
import datetime as dt
import hashlib, json, pickle, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

import replay
from fetch import AIRPORTS, HELPERS, TARGETS, get
from hindsight import Hindsight, Winner
from race import entry_class

HERE = Path(__file__).parent
MODELS, LEDGER = HERE / "data" / "models", HERE / "ledger"
RECIPE = "boosted_all"
OLDEST = pd.Timedelta(hours=2)  # USGS publishes about hourly; older than this counts as silent
FORECAST_LEVEL_DAYS = 2  # the models look back 24 hours on levels (and 7 days on rain)
GOOD_NOTICE = 3   # hours of warning we want
BARELY = 0.2      # feet over the line that count as a brush, not a flood
HOUR = pd.Timedelta(hours=1)


# ---------------------------------------------------------------- train

def version_name(year):
    """Changes whenever the recipe's code changes, so the ledger never mixes two models."""
    code = b"".join(f.read_bytes() for f in (HERE / "entries" / RECIPE / "entry.py", HERE / "entries" / RECIPE / f"{RECIPE}_features.py"))
    return f"{RECIPE}-{year}-{hashlib.sha1(code).hexdigest()[:6]}"


def _fit(kind, year):
    """Out-of-year predictions through `year`, then one model trained on all of it."""
    make = {"model": Winner, "twin": Hindsight}[kind]
    history, rows = replay.load("final")
    history = replay.History(*[d[: f"{year}-12-31 23:59"] for d in (history.level, history.rain, history.ahead)], history.sites)
    rows = rows[rows["t"].dt.year <= year]
    out = replay.cross_validate(make, history, rows, leak_check=False)
    entry = make()
    entry.fit(history, rows)
    folder = MODELS / version_name(year)
    folder.mkdir(parents=True, exist_ok=True)
    out.to_pickle(folder / f"{kind}_past.pkl")
    (folder / f"{kind}.pkl").write_bytes(pickle.dumps(entry))
    return replay.score(rows, out)


def train(year):
    with ProcessPoolExecutor(2) as pool:
        model, twin = pool.map(_fit, ["model", "twin"], [year, year])
    card = {"version": version_name(year), "trained_through": year, "threshold": model["threshold"], "twin_threshold": twin["threshold"],
            "score": model, "twin_score": twin}
    (MODELS / card["version"] / "card.json").write_text(json.dumps(card, indent=1))
    print(json.dumps(card, indent=1))


def load_model(version, kind="model"):
    return pickle.loads((MODELS / version / f"{kind}.pkl").read_bytes())


def card(version):
    return json.loads((MODELS / version / "card.json").read_text())


def champion():
    return json.loads((HERE / "champion.json").read_text())["version"]


def approve(version):
    card(version)  # must exist
    old = json.loads((HERE / "champion.json").read_text()) if (HERE / "champion.json").exists() else None
    history = (old["history"] + [old["version"]]) if old else []
    (HERE / "champion.json").write_text(json.dumps({"version": version, "approved": str(dt.date.today()), "history": history}, indent=1) + "\n")
    print("champion is now", version)


def challenge(version):
    if version != "none":
        card(version)  # must exist
    (HERE / "challenger.json").write_text(json.dumps({"version": version}) + "\n")
    print("challenger is now", version)


def challenger():
    f = HERE / "challenger.json"
    v = json.loads(f.read_text())["version"] if f.exists() else "none"
    return None if v in ("none", champion()) else v


# ---------------------------------------------------------------- grade and explain

def hindcast(version):
    """Predictions for every past row by models that never trained on that row's year."""
    c = card(version)
    history, rows = replay.load("final")
    parts = {}
    for kind in ("model", "twin"):
        past = pd.read_pickle(MODELS / version / f"{kind}_past.pkl")
        later = rows[rows["t"].dt.year > c["trained_through"]]
        parts[kind] = pd.concat([past, replay.predict(load_model(version, kind), history, later)]) if len(later) else past
    return history, rows, parts["model"], parts["twin"], c


def explain_floods(history, rows, model, twin, c):
    rows = rows[rows["fresh"]]
    f = replay.floods(rows)
    found = []
    for _, r in rows.groupby(f):
        site, reach = r["site"].iloc[0], r["reach"].iloc[0]
        notice = lambda out, bar: ((reach - r["t"])[out.loc[r.index, "p_flood"] >= bar] / HOUR).max()
        got, could = notice(model, c["threshold"]), notice(twin, c["twin_threshold"])
        level = history.level[site]
        over = level[reach : reach + 24 * HOUR].max() - history.sites.loc[site, "action"]
        before = level[reach - 6 * HOUR : reach]
        gained = np.nan_to_num(could) - np.nan_to_num(got)
        if got >= GOOD_NOTICE:
            why = "good warning"
        elif before.isna().mean() > 0.2 or len(r) < 5:
            why = "sensor gap"
        elif over < BARELY:
            why = "barely crossed"
        elif gained >= 1:
            why = "rain we couldn't see"
        else:
            why = "model"
        found.append(dict(sensor=history.sites.loc[site, "name"], reached=reach, feet_over=round(over, 1), rose_6h=round(level.asof(reach) - before.min(), 1),
                          notice_h=round(got, 1), with_rain_known_h=round(could, 1), why=why))
    return pd.DataFrame(found)


def explain_alarms(history, rows, model, twin, c):
    """Alerts not followed by a flood within 6 hours, one line per run of hours."""
    a = rows[(model["p_flood"] >= c["threshold"]) & ~rows["flood6"]].sort_values(["site", "t"])
    run = ((a["site"] != a["site"].shift()) | (a["t"].diff() > 6 * HOUR)).cumsum()
    found = []
    for _, r in a.groupby(run):
        site, start = r["site"].iloc[0], r["t"].iloc[0]
        short = history.sites.loc[site, "action"] - history.level[site][start : r["t"].iloc[-1] + 12 * HOUR].max()
        recent = history.level[site][start - 24 * HOUR : start].max() >= history.sites.loc[site, "action"]
        if short <= 0:
            why = "flood came, not within 6 h"
        elif recent:
            why = "still high after a flood"
        elif short <= 1:
            why = "close call (within 1 ft)"
        elif (twin.loc[r.index, "p_flood"] < c["twin_threshold"]).all():
            why = "rain stopped"
        else:
            why = "model"
        found.append(dict(sensor=history.sites.loc[site, "name"], first_alert=start, hours=len(r), feet_short=round(short, 1), why=why))
    return pd.DataFrame(found)


def storm(start, end, version=None):
    history, rows, model, twin, c = hindcast(version or champion())
    near = rows["t"].between(pd.Timestamp(start), pd.Timestamp(end) + 24 * HOUR)
    floods = explain_floods(history, rows[near], model, twin, c)
    alarms = explain_alarms(history, rows[near], model.loc[rows[near].index], twin, c)
    print(f"Storm {start} to {end}, judged by models that never trained on that year")
    print(floods.sort_values("reached").to_string(index=False) if len(floods) else "no floods")
    print("\nfalse alarms\n" + (alarms.to_string(index=False) if len(alarms) else "none"))


def audit(version=None):
    history, rows, model, twin, c = hindcast(version or champion())
    floods, alarms = explain_floods(history, rows, model, twin, c), explain_alarms(history, rows, model, twin, c)
    floods.to_csv(HERE / "data" / "audit_floods.csv", index=False)
    alarms.to_csv(HERE / "data" / "audit_alarms.csv", index=False)
    floods["result"] = np.where(floods["notice_h"].isna(), "missed", np.where(floods["notice_h"] >= GOOD_NOTICE, "3+ h", "under 3 h"))
    print(len(floods), "floods\n", pd.crosstab(floods["why"], floods["result"], margins=True).to_string())
    print("\n", len(alarms), "false alarms\n", alarms["why"].value_counts().to_string())


# ---------------------------------------------------------------- improve

def improve(name):
    """Same years, same referee, champion's recipe against a new one."""
    history, rows = replay.load("final")
    outs = {n: replay.cross_validate(entry_class(n), history, rows, leak_check=n == name) for n in (RECIPE, name)}
    old, new = (replay.score(rows, outs[n]) for n in (RECIPE, name))
    lead, low, high = replay.compare(rows, outs[name], outs[RECIPE])
    print(pd.DataFrame({RECIPE: old, name: new}).round(3).to_string())
    print(f"\nAP lead {lead:+.3f} (90% interval {low:+.3f} to {high:+.3f})")
    ok = low > 0 and new["caught"] >= old["caught"]
    print("PASSES: a person may adopt it" if ok else "REJECTED: not a clear gain, or it misses more floods")


# ---------------------------------------------------------------- live

def live_history(days=9, forecast=False, level_days=None):
    """Recent readings in the replay's shape. Kept to what was published by now.
    USGS can take over a minute for 9 days of levels, so ask for fewer when that is enough."""
    end = pd.Timestamp.now("UTC").tz_localize(None)
    d = json.loads(get(f"https://waterservices.usgs.gov/nwis/iv/?format=json&sites={','.join(TARGETS + HELPERS)}&parameterCd=00065&period=P{level_days or days}D"))
    grid = pd.date_range(end.floor("15min") - pd.Timedelta(days=days - 1), end.floor("15min"), freq="15min")
    level = pd.DataFrame(np.nan, index=grid, columns=TARGETS + HELPERS)
    for s in d["value"]["timeSeries"]:
        v = [(x["dateTime"], float(x["value"])) for x in s["values"][0]["value"] if float(x["value"]) > -9999]
        if v:
            t = pd.to_datetime([a for a, _ in v], utc=True).tz_localize(None)
            r = pd.Series([b for _, b in v], index=t).sort_index()
            level[s["sourceInfo"]["siteCode"][0]["value"]] = r[~r.index.duplicated()].reindex(grid, method="ffill", tolerance=pd.Timedelta("45min"))
    a, b = end - pd.Timedelta(days=days), end + pd.Timedelta(days=1)
    text = get("https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?data=p01i&tz=Etc/UTC&format=onlycomma&missing=empty&trace=0.0001"
               + "".join(f"&station={s}" for s in AIRPORTS) + f"&year1={a.year}&month1={a.month}&day1={a.day}&year2={b.year}&month2={b.month}&day2={b.day}")
    import io
    df = pd.read_csv(io.StringIO(text))
    df["hour"] = pd.to_datetime(df["valid"]).dt.ceil("h")
    rain = df.dropna(subset="p01i").pivot_table(index="hour", columns="station", values="p01i", aggfunc="max")
    rain = rain.reindex(pd.date_range(grid[0].floor("h"), end.floor("h"), freq="h")).reindex(columns=AIRPORTS)
    from build import site_table
    sites = site_table()
    return replay.History(level, rain, live_forecast(days) if forecast else pd.DataFrame(index=rain.index), sites)


def live_forecast(days):
    """Rain ahead, as forecast a day earlier: the same product the replay used."""
    from rain_ahead import POINTS
    parts = {}
    try:
        for name, (lat, lng) in POINTS.items():
            d = json.loads(get(f"https://previous-runs-api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lng}&past_days={days}&forecast_days=2&hourly=precipitation_previous_day1&models=gfs_seamless&precipitation_unit=inch"))["hourly"]
            parts[name] = pd.Series(d["precipitation_previous_day1"], index=pd.to_datetime(d["time"]), dtype=float)
    except Exception as e:
        print("rain forecast unavailable, so the challenger sits this one out:", str(e)[:100])
        return pd.DataFrame(index=pd.DatetimeIndex([]))
    return pd.DataFrame(parts)


def current_rows(h):
    """One row per sensor below action stage, from its own latest reading, so `t` differs between sensors."""
    end = h.level.index[-1]
    last = h.level[TARGETS].apply(lambda s: s.last_valid_index()).dropna()
    last = last[last >= end - OLDEST]
    rows = pd.DataFrame({"site": last.index, "t": pd.DatetimeIndex(last), "now": [h.level.at[t, s] for s, t in last.items()]})
    over = rows["now"] >= rows["site"].map(h.sites["action"]).astype(float)
    return rows[~over].reset_index(drop=True), len(TARGETS) - len(rows), int(over.sum())


def run_model(version, h, rows):
    """Forecasts for these rows; none when every sensor is already at action stage."""
    return load_model(version).predict(h, rows) if len(rows) else pd.DataFrame(columns=replay.OUTPUTS, dtype=float)


def record(history=None):
    version = champion()
    h = history or live_history(forecast=bool(challenger()), level_days=FORECAST_LEVEL_DAYS)
    end = h.level.index[-1]
    rows, silent, over = current_rows(h)
    outs = {version: run_model(version, h, rows)}
    out, rival = outs[version], challenger()
    covered = h.ahead.reindex(pd.date_range(end.floor("h"), periods=7, freq="h")).notna().any(axis=1).all()
    if rival and covered:
        outs[rival] = run_model(rival, h, rows)
    LEDGER.mkdir(exist_ok=True)
    made = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    with open(LEDGER / f"{end:%Y-%m}.jsonl", "a") as f:
        for name, o in outs.items():
            for i, r in rows.iterrows():
                f.write(json.dumps({"made": made, "t": r["t"].isoformat(), "site": r["site"], "now": round(r["now"], 2), "model": name,
                                    **{k: round(float(o.loc[i, k]), 4) for k in replay.OUTPUTS}, "alert": bool(o.loc[i, "p_flood"] >= card(name)["threshold"])}) + "\n")
    show = rows.assign(name=rows["site"].map(h.sites["name"]), **out).sort_values("p_flood", ascending=False)
    print(f"recorded {len(rows)} predictions at {end} UTC, from readings {(end - rows['t']).min() / HOUR:.1f}-{(end - rows['t']).max() / HOUR:.1f} h old; {silent} sensors silent, {over} already at action stage; airports reporting: {int(h.rain.iloc[-3:].notna().any().sum())}/{len(AIRPORTS)}")
    if rival:
        print("challenger", rival, "recorded too" if rival in outs else "NOT recorded: no rain forecast")
    print(show[["name", "now", "level3", "level6", "p_flood"]].head(5).round(3).to_string(index=False))
    return h, rows.join(out)


def outcomes(folder):
    """Logged lines whose 6 hours are up, with what the water then did."""
    past = [json.loads(l) for f in sorted(folder.glob("*.jsonl")) for l in f.read_text().splitlines()]
    if not past:
        return print("nothing recorded yet")
    d = pd.DataFrame(past)
    d["t"] = pd.to_datetime(d["t"])
    ready = d[d["t"] + 6.5 * HOUR <= pd.Timestamp.now("UTC").tz_localize(None)]
    if ready.empty:
        return print(f"{len(d)} predictions recorded; none is 6 hours old yet")
    span = (pd.Timestamp.now("UTC").tz_localize(None) - ready["t"].min()).days + 2
    if span > 110:
        raise SystemExit("USGS live data only reaches back 120 days: run fetch.py and build.py for older predictions")
    h = live_history(span)
    top = lambda r: h.level[r["site"]][r["t"] + pd.Timedelta("15min") : r["t"] + 6 * HOUR]
    peak = [top(r).max() if top(r).notna().sum() >= 20 else np.nan for _, r in ready.iterrows()]
    ready = ready.assign(peak=peak).dropna(subset="peak")
    ready["flooded"] = ready["peak"] >= ready["site"].map(h.sites["action"]).astype(float)
    y6 = [h.level[r["site"]].asof(r["t"] + 6 * HOUR) for _, r in ready.iterrows()]
    return ready.assign(y6=y6)


def grade():
    ready = outcomes(LEDGER)
    if ready is None:
        return
    ready["miss"] = (ready["level6"] - ready["y6"]).abs()
    for name, g in ready.groupby("model"):
        print(f"{name}: graded {len(g)} predictions, {int(g['flooded'].sum())} led to action stage")
        print("  alerts right / wrong:", int((g["alert"] & g["flooded"]).sum()), "/", int((g["alert"] & ~g["flooded"]).sum()),
              "| floods not alerted:", int((~g["alert"] & g["flooded"]).sum()), "| 6 h level error:", round(float(g["miss"].mean()), 2), "ft",
              "| chance error (Brier x1000):", round(float(((g["p_flood"] - g["flooded"]) ** 2).mean() * 1000), 2))


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in ("record", "grade", "storm", "audit", "improve", "train", "challenge", "approve"):
        raise SystemExit(__doc__)
    args = [int(a) if sys.argv[1] == "train" else a for a in sys.argv[2:]]
    globals()[sys.argv[1]](*args)
