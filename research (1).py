"""Refinement study for gold. Generates a wide pool of trades from 2 years of history, then asks:
which combinations of filters work in the FIRST year (training) AND still work in the SECOND year (untouched test)?

    python research.py --m5 m5.csv --d d.csv --w w.csv --m m.csv [--step 6] [--out research.json]
Results are printed as a table. Nothing here changes the live engine.
"""
import argparse
import itertools
import json
import datetime as dt

import config as C
import backtest


def pool(m5, htf, min_rr, step):
    return pool_for("XAUUSD", m5, htf, min_rr, step)


def pool_for(sym, m5, htf, min_rr, step):
    C.MIN_RR, C.MIN_BIAS, C.MIN_SCORE, C.MAX_SIGNALS_PER_DAY = min_rr, 0.0, 3.0, 40
    C.RULES = {}
    rows = []
    for s in backtest.run(sym, m5, htf, step, progress=False):
        if s["status"] in ("won", "lost"):
            rows.append({"t": s["created"], "hour": dt.datetime.fromtimestamp(s["created"], dt.timezone.utc).hour,
                         "r": s["r"], "won": s["status"] == "won", "rr": s["rr"], "score": s["score"], "bias": s.get("bias", 0),
                         "n": len(s["strategies"]), "strats": s["strategies"], "horizon": s["horizon"], "sl_pips": s.get("sl_pips") or 0})
    return rows


SESSIONS = {"any": range(24), "london": range(7, 12), "newyork": range(12, 17), "london+ny": range(7, 17)}


def stat(rows):
    n = len(rows)
    if not n:
        return {"n": 0, "win": None, "avg_r": None}
    return {"n": n, "win": round(100 * sum(r["won"] for r in rows) / n, 1), "avg_r": round(sum(r["r"] for r in rows) / n, 2)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--m5", required=True)
    for tf in ("d", "w", "m"):
        ap.add_argument(f"--{tf}")
    ap.add_argument("--step", type=int, default=6)
    ap.add_argument("--out", default="research.json")
    a = ap.parse_args()
    htf = {tf.upper(): backtest.read_csv(getattr(a, tf)) for tf in ("d", "w", "m") if getattr(a, tf)}
    m5 = backtest.read_csv(a.m5)
    out = {"combos": []}
    for min_rr in (2.0, 3.0):
        rows = pool(m5, htf, min_rr, a.step)
        if not rows:
            continue
        mid = (rows[0]["t"] + rows[-1]["t"]) / 2
        print(f"\n=== minimum RR 1:{min_rr:g}: {len(rows)} raw trades ===", flush=True)
        res = []
        for sess, minb, mins, minn, hz in itertools.product(SESSIONS, (0, 2, 3, 4), (3, 6, 8, 10), (1, 2), ("any", "scalp", "intraday")):
            sel = [r for r in rows if r["hour"] in SESSIONS[sess] and r["bias"] >= minb and r["score"] >= mins and r["n"] >= minn and (hz == "any" or r["horizon"] == hz)]
            tr, te = stat([r for r in sel if r["t"] < mid]), stat([r for r in sel if r["t"] >= mid])
            res.append({"min_rr": min_rr, "session": sess, "min_bias": minb, "min_score": mins, "min_strategies": minn, "horizon": hz, "train": tr, "test": te})
        # choose using TRAIN only: enough trades and clearly positive
        ok = [x for x in res if x["train"]["n"] >= 20 and x["train"]["avg_r"] is not None and x["train"]["avg_r"] > 0.25]
        ok.sort(key=lambda x: -x["train"]["avg_r"])
        for x in ok[:12]:
            tr, te = x["train"], x["test"]
            print(f"{x['session']:10} bias>={x['min_bias']} score>={x['min_score']} strats>={x['min_strategies']} {x['horizon']:8} | train n={tr['n']} win={tr['win']}% avgR={tr['avg_r']} | TEST n={te['n']} win={te['win']}% avgR={te['avg_r']}", flush=True)
        out["combos"] += ok[:12]
        out[f"raw_rr{min_rr:g}"] = {"all": stat(rows), "first_half": stat([r for r in rows if r["t"] < mid]), "second_half": stat([r for r in rows if r["t"] >= mid])}
    days = (m5[-1]["t"] - m5[0]["t"]) / 86400
    out["days"] = round(days)
    json.dump(out, open(a.out, "w"), indent=1)
    print("\ndays covered:", round(days))


if __name__ == "__main__":
    main()
