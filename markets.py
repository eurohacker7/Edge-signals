"""Do the same strict rule on other markets? Each market is tested in two halves (first year / second year).
    python markets.py hist2 [step]
The rule is fixed in advance (no tuning per market): higher timeframes agree (2+), score 6+, at least 1:2,
and a session window. Only markets that are positive in BOTH halves are worth switching on."""
import datetime as dt
import os
import sys

import backtest
import config as C
import research

SESSIONS = {"london": range(7, 12), "newyork": range(12, 17), "london+ny": range(7, 17)}
NAMES = {"eurusd": "EURUSD", "gbpusd": "GBPUSD", "usdjpy": "USDJPY", "audusd": "AUDUSD", "ethusd": "ETHUSD"}


def main(d, step):
    C.RULES = {}
    for name, sym in NAMES.items():
        p = lambda tf: os.path.join(d, f"{name}_{tf}.csv")
        if not os.path.exists(p("m5")):
            continue
        m5 = backtest.read_csv(p("m5"))
        htf = {tf.upper(): backtest.read_csv(p(tf)) for tf in ("d", "w", "m") if os.path.exists(p(tf))}
        if len(m5) < 20000:
            print(f"\n{sym}: not enough history ({len(m5)} candles), skipped", flush=True)
            continue
        days = (m5[-1]["t"] - m5[0]["t"]) / 86400
        rows = research.pool_for(sym, m5, htf, 2.0, step)
        mid = (m5[0]["t"] + m5[-1]["t"]) / 2
        print(f"\n=== {sym}: {len(m5)} candles, {days:.0f} days, {len(rows)} raw trades ===", flush=True)
        for sess, hrs in SESSIONS.items():
            sel = [r for r in rows if r["hour"] in hrs and r["bias"] >= 2 and r["score"] >= 6]
            a, b = research.stat([r for r in sel if r["t"] < mid]), research.stat([r for r in sel if r["t"] >= mid])
            per_wk = round(len(sel) / (days / 7), 2)
            ok = a["avg_r"] is not None and b["avg_r"] is not None and a["avg_r"] > 0 and b["avg_r"] > 0
            print(f"{sess:10} ~{per_wk}/week | year1 n={a['n']} win={a['win']}% R={a['avg_r']} | year2 n={b['n']} win={b['win']}% R={b['avg_r']} | {'PASS' if ok else 'fail'}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "hist2", int(sys.argv[2]) if len(sys.argv) > 2 else 6)
