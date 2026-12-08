"""Round 2 for gold: tries smarter FILTERS and smarter EXITS (breakeven, partial profit, shorter targets).
Everything is judged on three separate periods so a lucky stretch can't fool us.
    python research2.py --m5 m5.csv --d d.csv --w w.csv --m m.csv [--step 6]
"""
import argparse
import bisect
import datetime as dt
import itertools
import json

import backtest
import config as C

EXITS = ("fixed", "tp15", "tp2", "be1", "half")


def simulate(s, m5, times, mode):
    """Replay one trade on the 5-minute candles with a given exit style. Worst case when stop and target touch in one candle."""
    d = 1 if s["dir"] == "BUY" else -1
    e, sl = s["entry"], s["sl"]
    risk = abs(e - sl)
    cost = C.COST.get("XAUUSD", 0.0) / risk
    if s["order"] == "market":
        i = bisect.bisect_left(times, s["created"])
    elif s.get("filled_at"):
        i = bisect.bisect_right(times, s["filled_at"])
    else:
        return None
    end = s["expires"] + 12 * 3600
    tp = s["tp"]
    if mode == "tp15":
        tp = e + d * 1.5 * risk
    elif mode == "tp2":
        tp = e + d * 2.0 * risk
    one_r = e + d * risk
    stop, moved, banked = sl, False, 0.0
    while i < len(m5) and m5[i]["t"] < end:
        x = m5[i]
        i += 1
        hit_stop = x["l"] <= stop if d == 1 else x["h"] >= stop
        if hit_stop:
            if moved:
                return banked - cost
            return -1.0 - cost
        if mode in ("be1", "half") and not moved and ((x["h"] >= one_r) if d == 1 else (x["l"] <= one_r)):
            moved, stop = True, e
            if mode == "half":
                banked = 0.5
            continue
        if (x["h"] >= tp) if d == 1 else (x["l"] <= tp):
            r_tp = abs(tp - e) / risk
            return (banked + (0.5 if mode == "half" else 1.0) * r_tp) - cost
    return -cost


def build(m5, htf, step):
    C.MIN_RR, C.MIN_BIAS, C.MIN_SCORE, C.MAX_SIGNALS_PER_DAY = 2.0, 0.0, 3.0, 40
    times = [x["t"] for x in m5]
    rows = []
    for s in backtest.run("XAUUSD", m5, htf, step, progress=False):
        if s["order"] != "market" and not s.get("filled_at"):
            continue
        t = dt.datetime.fromtimestamp(s["created"], dt.timezone.utc)
        row = {"t": s["created"], "hour": t.hour, "wd": t.weekday(), "bias": s.get("bias", 0), "score": s["score"], "n": len(s["strategies"]),
               "crt": "CRT" in s["strategies"], "hz": s["horizon"], "order": s["order"], "sl_pips": s.get("sl_pips") or 0}
        for m in EXITS:
            row[m] = simulate(s, m5, times, m)
        rows.append(row)
    return rows


def st(rows, m):
    n = len(rows)
    if not n:
        return None
    return {"n": n, "win": round(100 * sum(r[m] > 0.05 for r in rows) / n), "avg": round(sum(r[m] for r in rows) / n, 2)}


SESS = {"any": range(24), "london": range(7, 12), "newyork": range(12, 17)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--m5", required=True)
    for tf in ("d", "w", "m"):
        ap.add_argument(f"--{tf}")
    ap.add_argument("--step", type=int, default=6)
    a = ap.parse_args()
    htf = {tf.upper(): backtest.read_csv(getattr(a, tf)) for tf in ("d", "w", "m") if getattr(a, tf)}
    m5 = backtest.read_csv(a.m5)
    rows = build(m5, htf, a.step)
    if not rows:
        print("no trades")
        return
    t0, t1 = rows[0]["t"], rows[-1]["t"]
    cut = [t0 + (t1 - t0) * k / 3 for k in (1, 2)]
    part = lambda r: 0 if r["t"] < cut[0] else (1 if r["t"] < cut[1] else 2)
    print(f"{len(rows)} raw trades over 730 days (min 1:2). Exits: fixed=original target, tp15/tp2=target 1.5R/2R, be1=stop to breakeven at +1R, half=bank half at +1R then breakeven", flush=True)
    res = []
    for sess, minb, mins, crt, hz, wd, slb, ex in itertools.product(SESS, (0, 2, 4), (3, 6, 8), (False, True), ("any", "scalp", "intraday"), ("all", "midweek"), ("any", "20-35"), EXITS):
        sel = [r for r in rows if r["hour"] in SESS[sess] and r["bias"] >= minb and r["score"] >= mins and (not crt or r["crt"]) and (hz == "any" or r["hz"] == hz)
               and (wd == "all" or r["wd"] in (1, 2, 3)) and (slb == "any" or 20 <= r["sl_pips"] <= 35)]
        parts = [[r for r in sel if part(r) == k] for k in range(3)]
        if min(len(p) for p in parts) < 8:
            continue
        stats = [st(p, ex) for p in parts]
        # chosen on the first two periods only; the third is the untouched exam
        if stats[0]["avg"] > 0.1 and stats[1]["avg"] > 0.1:
            res.append((min(stats[0]["avg"], stats[1]["avg"]), dict(sess=sess, bias=minb, score=mins, crt=crt, hz=hz, wd=wd, sl=slb, exit=ex), stats))
    res.sort(key=lambda x: -x[0])
    seen, shown = set(), 0
    for _, k, s in res:
        sig = tuple(round(x["avg"], 2) for x in s)
        if sig in seen:
            continue
        seen.add(sig)
        shown += 1
        print(f"{k['sess']:7} b>={k['bias']} sc>={k['score']} crt={int(k['crt'])} {k['hz']:8} {k['wd']:7} sl={k['sl']:5} exit={k['exit']:5} | P1 n={s[0]['n']} win={s[0]['win']}% R={s[0]['avg']} | P2 n={s[1]['n']} win={s[1]['win']}% R={s[1]['avg']} | EXAM n={s[2]['n']} win={s[2]['win']}% R={s[2]['avg']}", flush=True)
        if shown >= 20:
            break
    print("candidates passing the first two periods:", len(res))


if __name__ == "__main__":
    main()
