"""Download about 2 years of past prices from Binance (public, no key) for the backtest.

    python fetch_history.py OUTDIR           -> OUTDIR/btc_m5.csv, btc_d.csv, btc_w.csv, btc_m.csv and the same for paxg (gold-backed token)
"""
import csv
import json
import os
import sys
import time
import urllib.parse
import urllib.request

HOSTS = ("https://data-api.binance.vision", "https://api.binance.com", "https://api1.binance.com")
YEARS = 2


def get(path, q):
    last = None
    for host in HOSTS:
        for k in range(3):
            try:
                with urllib.request.urlopen(host + path + "?" + urllib.parse.urlencode(q), timeout=30) as r:
                    return json.loads(r.read().decode())
            except Exception as e:
                last = e
                time.sleep(1 + k)
    raise RuntimeError(f"Binance unreachable: {last}")


def klines(symbol, interval, start_ms, end_ms, fetch=get):
    out, cur = [], start_ms
    while cur < end_ms:
        rows = fetch("/api/v3/klines", {"symbol": symbol, "interval": interval, "startTime": cur, "limit": 1000})
        if not rows:
            break
        for r in rows:
            if r[6] / 1000 > end_ms / 1000:      # still forming
                continue
            out.append((r[0] // 1000, r[1], r[2], r[3], r[4], r[5]))
        nxt = rows[-1][0] + 1
        if nxt <= cur:
            break
        cur = nxt
        if len(rows) < 1000:
            break
    return out


def save(path, rows):
    with open(path, "w", newline="") as f:
        csv.writer(f).writerows(rows)


def main(outdir, fetch=get):
    os.makedirs(outdir, exist_ok=True)
    end = int(time.time() * 1000)
    start = end - int(YEARS * 365.25 * 86400 * 1000)
    for name, sym in (("btc", "BTCUSDT"), ("paxg", "PAXGUSDT")):
        for tf, iv, back in (("m5", "5m", start), ("d", "1d", start - 200 * 86400000), ("w", "1w", start - 150 * 7 * 86400000), ("m", "1M", start - 40 * 31 * 86400000)):
            rows = klines(sym, iv, back, end, fetch)
            save(os.path.join(outdir, f"{name}_{tf}.csv"), rows)
            print(name, tf, len(rows), "candles", flush=True)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "hist")
