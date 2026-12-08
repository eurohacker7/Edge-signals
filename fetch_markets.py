"""Download about 2 years of history for the extra markets (Twelve Data for forex, Binance for ETH).
    python fetch_markets.py OUTDIR       (needs the TWELVEDATA_KEY environment variable)
Writes OUTDIR/<name>_m5.csv, _d.csv, _w.csv, _m.csv. The free Twelve Data plan allows 8 requests a minute, so this is slow on purpose."""
import calendar
import csv
import datetime as dt
import json
import os
import sys
import time
import urllib.parse
import urllib.request

import fetch_history as FH

TD = {"eurusd": "EUR/USD", "gbpusd": "GBP/USD", "usdjpy": "USD/JPY", "audusd": "AUD/USD"}
YEARS = 2
SLEEP = 8.5
IV = {"m5": "5min", "d": "1day", "w": "1week", "m": "1month"}


def td_get(q, get=None):
    q = dict(q, apikey=os.environ.get("TWELVEDATA_KEY", ""), order="ASC", timezone="UTC")
    url = "https://api.twelvedata.com/time_series?" + urllib.parse.urlencode(q)
    for k in range(6):
        try:
            d = (get or (lambda u: json.loads(urllib.request.urlopen(u, timeout=40).read().decode())))(url)
        except Exception as e:
            d = {"status": "error", "message": str(e)}
        if d.get("status") == "error" and ("limit" in str(d.get("message", "")).lower() or "credits" in str(d.get("message", "")).lower()):
            time.sleep(65)
            continue
        return d
    return d


def parse(values):
    out = []
    for r in values:
        ts = r["datetime"] + (" 00:00:00" if len(r["datetime"]) == 10 else "")
        t = calendar.timegm(dt.datetime.strptime(ts, "%Y-%m-%d %H:%M:%S").timetuple())
        out.append((t, r["open"], r["high"], r["low"], r["close"], r.get("volume") or 0))
    return out


def history(symbol, tf, start, get=None, sleep=SLEEP):
    rows, end = {}, None
    for page in range(80):
        q = {"symbol": symbol, "interval": IV[tf], "outputsize": 5000}
        if end:
            q["end_date"] = end
        d = td_get(q, get)
        time.sleep(sleep)
        if "values" not in d or not d["values"]:
            print("   stop:", d.get("message", "no more data"), flush=True)
            break
        got = parse(d["values"])
        for r in got:
            rows[r[0]] = r
        first = min(r[0] for r in got)
        if first <= start or len(got) < 100 or tf != "m5":
            break
        end = dt.datetime.fromtimestamp(first - 300, dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    return [rows[t] for t in sorted(rows) if t >= start - 400 * 86400 * (tf != "m5")]


def main(outdir, get=None, sleep=SLEEP):
    os.makedirs(outdir, exist_ok=True)
    end = int(time.time())
    start = end - int(YEARS * 365.25 * 86400)
    for name, sym in TD.items():
        for tf in ("m5", "d", "w", "m"):
            rows = history(sym, tf, start, get, sleep)
            if tf == "m5":
                rows = [r for r in rows if r[0] >= start]
            FH.save(os.path.join(outdir, f"{name}_{tf}.csv"), rows)
            span = f"{dt.datetime.utcfromtimestamp(rows[0][0]):%Y-%m-%d}" if rows else "-"
            print(name, tf, len(rows), "candles from", span, flush=True)
    # ETH from Binance
    now_ms, start_ms = end * 1000, start * 1000
    for tf, iv, back in (("m5", "5m", start_ms), ("d", "1d", start_ms - 200 * 86400000), ("w", "1w", start_ms - 150 * 7 * 86400000), ("m", "1M", start_ms - 40 * 31 * 86400000)):
        rows = FH.klines("ETHUSDT", iv, back, now_ms)
        FH.save(os.path.join(outdir, f"ethusd_{tf}.csv"), rows)
        print("ethusd", tf, len(rows), "candles", flush=True)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "hist2")
