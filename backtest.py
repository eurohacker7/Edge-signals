"""Replay the rules over past prices and measure what would really have happened.

    python backtest.py --symbol XAUUSD --m5 xauusd_m5.csv [--d d.csv --w w.csv --m m.csv] [--step 3]

CSV columns: time (epoch seconds or 'YYYY-MM-DD HH:MM:SS' UTC), open, high, low, close[, volume].
Only candles that had already CLOSED at each moment are used (no peeking into the future).
"""
import argparse
import bisect
import calendar
import csv
import datetime as dt
import json
import os

import config as C
import engine, ta, tracker


def read_csv(path):
    out = []
    with open(path) as f:
        for r in csv.reader(f):
            try:
                t = float(r[0])
            except ValueError:
                try:
                    t = calendar.timegm(dt.datetime.strptime(r[0][:19], "%Y-%m-%d %H:%M:%S").timetuple())
                except ValueError:
                    continue
            out.append({"t": int(t), "o": float(r[1]), "h": float(r[2]), "l": float(r[3]), "c": float(r[4]), "v": float(r[5]) if len(r) > 5 else 0.0})
    return sorted(out, key=lambda x: x["t"])


def run(sym, m5, htf=None, step=3, start_bars=2500, progress=False):
    cfg = C.SYMBOLS[sym]
    series = {"M5": m5}
    for tf in ("M15", "H1", "H4", "D", "W", "M"):
        series[tf] = (htf or {}).get(tf) or ta.resample(m5, tf)
    ends = {tf: [ta.tf_end(x["t"], tf) for x in c] for tf, c in series.items()}
    signals, week_cache = [], {}
    for i in range(start_bars, len(m5) - 1, step):
        now = m5[i]["t"] + 300
        view = {}
        for tf, c in series.items():
            k = bisect.bisect_right(ends[tf], now)
            view[tf] = c[max(0, k - C.TF_BARS[tf]):k]
        if len(view["M15"]) < 60 or len(view["H4"]) < 40:
            continue
        today0 = now - now % 86400
        if sum(1 for s in signals if s["created"] >= today0) >= C.MAX_SIGNALS_PER_DAY:
            continue
        open_s = [s for s in signals if s["status"] in ("pending", "open")]
        recent = [s for s in signals if s["created"] > now - 6 * 3600]
        fresh, _ = engine.analyze(sym, cfg, view, [], open_s, recent)
        for s in fresh:
            s["source"] = "engine"
            nxt = m5[i + 1: i + 1 + int((C.EXPIRY_HOURS[s["horizon"]] + 14) * 12)]
            tracker.update([s], {sym: nxt})
            signals.append(s)
        if progress and (i // step) % 2000 == 0:
            print(f"  ... {i}/{len(m5)} candles, {len(signals)} signals")
    return signals


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", required=True)
    ap.add_argument("--m5", required=True)
    for tf in ("d", "w", "m"):
        ap.add_argument(f"--{tf}")
    ap.add_argument("--step", type=int, default=3)
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "backtest.json"))
    a = ap.parse_args()
    htf = {tf.upper(): read_csv(getattr(a, tf)) for tf in ("d", "w", "m") if getattr(a, tf)}
    m5 = read_csv(a.m5)
    sigs = run(a.symbol, m5, htf, a.step, progress=True)
    st = tracker.stats(sigs)
    st.update({"symbol": a.symbol, "from": m5[0]["t"], "to": m5[-1]["t"], "signals_generated": len(sigs),
               "note": "Backtest on past prices. Past results do not guarantee future results."})
    prev = {}
    if os.path.exists(a.out):
        try:
            prev = json.load(open(a.out))
        except ValueError:
            prev = {}
    prev[a.symbol] = st
    json.dump(prev, open(a.out, "w"), indent=1)
    print(json.dumps(st["all"], indent=1))


if __name__ == "__main__":
    main()
