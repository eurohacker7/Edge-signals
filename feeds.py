"""Market-data providers. All use only the Python standard library (no installs needed)."""
import json
import os
import time
import urllib.parse
import urllib.request

import config as C
from ta import TF_SECONDS

BINANCE_TF = {"M1": "1m", "M5": "5m", "M15": "15m", "H1": "1h", "H4": "4h", "D": "1d", "W": "1w", "M": "1M"}
OANDA_TF = {tf: tf for tf in ("M1", "M5", "M15", "H1", "H4", "D", "W", "M")}
TD_TF = {"M1": "1min", "M5": "5min", "M15": "15min", "H1": "1h", "H4": "4h", "D": "1day", "W": "1week", "M": "1month"}


def _get(url, headers=None, tries=3):
    last = None
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers=headers or {"User-Agent": "signal-engine"})
            with urllib.request.urlopen(req, timeout=25) as r:
                return json.loads(r.read().decode())
        except Exception as e:  # network hiccup: retry
            last = e
            time.sleep(1.5 * (k + 1))
    raise RuntimeError(f"request failed: {last}")


def binance(code, tf, n, end=None):
    q = {"symbol": code, "interval": BINANCE_TF[tf], "limit": min(n, 1000)}
    if end:
        q["endTime"] = int(end * 1000) - 1
    # api.binance.com refuses some countries (GitHub's servers are in the US), so try the public-data mirror first
    rows, last = None, None
    for host in ("https://data-api.binance.vision", "https://api.binance.com", "https://api1.binance.com"):
        try:
            rows = _get(host + "/api/v3/klines?" + urllib.parse.urlencode(q), tries=2)
            break
        except RuntimeError as e:
            last = e
    if rows is None:
        raise RuntimeError(f"Binance unreachable: {last}")
    now = time.time()
    out = []
    for r in rows:
        if r[6] / 1000 > now:          # candle still forming: skip it
            continue
        out.append({"t": r[0] // 1000, "o": float(r[1]), "h": float(r[2]), "l": float(r[3]), "c": float(r[4]), "v": float(r[5])})
    return out


def oanda(code, tf, n, end=None):
    token = os.environ.get("OANDA_TOKEN")
    if not token:
        raise RuntimeError("OANDA_TOKEN is not set")
    host = os.environ.get("OANDA_HOST", "https://api-fxpractice.oanda.com")
    q = {"granularity": OANDA_TF[tf], "count": min(n, 5000), "price": "M"}
    if end:
        q["to"] = int(end)
    d = _get(f"{host}/v3/instruments/{code}/candles?" + urllib.parse.urlencode(q),
             {"Authorization": f"Bearer {token}", "User-Agent": "signal-engine"})
    out = []
    for r in d["candles"]:
        if not r.get("complete"):
            continue
        m = r["mid"]
        out.append({"t": int(float(r["time"])), "o": float(m["o"]), "h": float(m["h"]), "l": float(m["l"]), "c": float(m["c"]), "v": float(r.get("volume", 0))})
    return out


def twelvedata(code, tf, n, end=None):
    key = os.environ.get("TWELVEDATA_KEY")
    if not key:
        raise RuntimeError("TWELVEDATA_KEY is not set")
    q = {"symbol": code, "interval": TD_TF[tf], "outputsize": min(n, 5000), "apikey": key, "order": "ASC", "timezone": "UTC"}
    d = _get("https://api.twelvedata.com/time_series?" + urllib.parse.urlencode(q))
    if d.get("status") == "error" or "values" not in d:
        raise RuntimeError(f"Twelve Data: {d.get('message', 'no data')}")
    import calendar, datetime as dt
    out = []
    for r in d.get("values", []):
        ts = r["datetime"] + (" 00:00:00" if len(r["datetime"]) == 10 else "")
        t = calendar.timegm(dt.datetime.strptime(ts, "%Y-%m-%d %H:%M:%S").timetuple())
        out.append({"t": t, "o": float(r["open"]), "h": float(r["high"]), "l": float(r["low"]), "c": float(r["close"]), "v": float(r.get("volume") or 0)})
    now = time.time()
    return [x for x in out if x["t"] + TF_SECONDS[tf] <= now]


CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "htf_cache.json")
HTF_REFRESH = 3300      # re-download H4/D/W/M at most about once an hour


def _derive(c5, tf):
    """Build M15/H1 from 5-minute candles, dropping the partial first and still-forming last candle."""
    from ta import resample, tf_end
    out = resample(c5, tf)
    if out and out[0]["t"] < c5[0]["t"]:
        out = out[1:]
    if out and tf_end(out[-1]["t"], tf) > c5[-1]["t"] + 300:
        out = out[:-1]
    return out


def twelvedata_saver(code):
    """The free plan allows 800 requests a day, so: 1 request for 5-minute candles every run,
    M15 and H1 built from them, and H4/D/W/M (4 requests) refreshed only about once an hour."""
    c5 = twelvedata(code, "M5", 5000)
    out = {"M5": c5[-C.TF_BARS["M5"]:], "M15": _derive(c5, "M15")[-C.TF_BARS["M15"]:], "H1": _derive(c5, "H1")[-C.TF_BARS["H1"]:]}
    cache = {}
    try:
        with open(CACHE_FILE) as f:
            cache = json.load(f)
    except (OSError, ValueError):
        pass
    key = f"{code}"
    entry = cache.get(key) or {}
    if time.time() - entry.get("at", 0) > HTF_REFRESH or any(tf not in entry.get("c", {}) for tf in ("H4", "D", "W", "M")):
        fresh = {}
        for tf in ("H4", "D", "W", "M"):
            fresh[tf] = twelvedata(code, tf, C.TF_BARS[tf])
            time.sleep(1)
        entry = {"at": int(time.time()), "c": fresh}
        cache[key] = entry
        os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
        with open(CACHE_FILE, "w") as f:
            json.dump(cache, f)
    out.update(entry["c"])
    return out


PROVIDERS = {"binance": binance, "oanda": oanda, "twelvedata": twelvedata}


def fetch_all(sym):
    cfg = C.SYMBOLS[sym]
    fn = PROVIDERS[os.environ.get(f"PROVIDER_{sym}") or cfg["provider"]]
    code = os.environ.get(f"CODE_{sym}") or cfg["code"]
    if fn is twelvedata:
        return twelvedata_saver(code)
    return {tf: fn(code, tf, n) for tf, n in C.TF_BARS.items() if tf != "M1"}
