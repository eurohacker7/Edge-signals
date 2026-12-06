"""Run:  python3 tests.py     (uses made-up prices, so it checks the machinery, NOT profitability)"""
import random, time, json, os, tempfile
import ta, tracker, config as C, engine, strategies, run, backtest
from strategies import Ctx

def candle(t, o, h, l, c, v=100): return {"t": t, "o": o, "h": h, "l": l, "c": c, "v": v}

def synth(days=40, start=2000.0, seed=1, drift=0.0):
    """Random-walk 5-minute candles with calmer Asia and livelier London/NY hours."""
    rnd = random.Random(seed); out = []; p = start; t0 = 1_700_006_400 - 1_700_006_400 % 86400 - days * 86400
    for i in range(days * 288):
        t = t0 + i * 300; h = (t % 86400) / 3600
        vol = 0.35 if h < 6 else 0.9 if 7 <= h < 17 else 0.5
        o = p; mv = rnd.gauss(drift, vol); c = o + mv
        out.append(candle(t, o, max(o, c) + abs(rnd.gauss(0, vol / 2)), min(o, c) - abs(rnd.gauss(0, vol / 2)), c, rnd.randint(50, 300))); p = c
    return out

def htf_from(m5):
    return {tf: ta.resample(m5, tf) for tf in ("M15", "H1", "H4", "D", "W", "M")}

def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond: raise SystemExit(1)

# ---- resample keeps OHLC right and calendar boundaries right
m5 = synth(10)
d = ta.resample(m5, "D")
day = [x for x in m5 if d[2]["t"] <= x["t"] < d[2]["t"] + 86400]
check("resample daily OHLC", d[2]["h"] == max(x["h"] for x in day) and d[2]["l"] == min(x["l"] for x in day) and d[2]["o"] == day[0]["o"] and d[2]["c"] == day[-1]["c"])
w = ta.resample(m5, "W"); check("weekly candles start on Monday", all(ta.utc(x["t"]).weekday() == 0 for x in w))

# ---- trend / swings
import math
def zig(i): return 100 + 0.8 * i + 5 * math.sin(i / 2.2)
up = [candle(i * 3600, zig(i), zig(i) + 1, zig(i) - 1, zig(i + 0.3)) for i in range(80)]
check("uptrend detected", ta.trend(up) == 1)
check("downtrend detected", ta.trend([dict(x, o=-x["o"] + 300, h=-x["l"] + 300, l=-x["h"] + 300, c=-x["c"] + 300) for x in up]) == -1)

# ---- MSNR freshness
c = [candle(i * 86400, 100, 101, 99, 100) for i in range(5)]
c[2] = candle(2 * 86400, 100, 106, 99.5, 105)      # peak close 105 -> A-level
c[3] = candle(3 * 86400, 104.5, 104.8, 100, 101)
c[4] = candle(4 * 86400, 101, 102, 100, 101)
lv = [l for l in strategies.msnr_levels(c, "D") if l["kind"] == "A"]
check("MSNR A-level found and fresh (no wick touched 105 afterwards)", lv and lv[0]["p"] == 105 and lv[0]["fresh"])
c[4] = candle(4 * 86400, 101, 105.4, 100, 101)     # wick touches 105
lv = [l for l in strategies.msnr_levels(c, "D") if l["kind"] == "A"]
check("MSNR level becomes unfresh after a wick touch", lv and not lv[0]["fresh"])

# ---- tracker outcomes
def sig(**k):
    s = {"id": "x", "symbol": "XAUUSD", "dir": "BUY", "entry": 100, "sl": 99, "tp": 103, "rr": 3, "created": 0, "expires": 10**9, "status": "pending", "order": "limit", "source": "engine", "strategies": ["T"], "horizon": "scalp"}
    s.update(k); return s
cs = [candle(300, 101, 101.5, 100.5, 101), candle(600, 101, 101, 99.8, 100.2), candle(900, 100.2, 103.5, 100, 103)]
s = tracker.update([sig()], {"XAUUSD": cs})[0]; check("limit fills then hits target = won (+3R)", s["status"] == "won" and s["r"] == 3)
cs2 = [candle(300, 100.5, 101, 99.8, 100.2), candle(600, 100.2, 100.4, 98.9, 99)]
check("fills then stop = lost (-1R)", tracker.update([sig()], {"XAUUSD": cs2})[0]["status"] == "lost")
cs3 = [candle(300, 100.5, 103.5, 98.5, 100)]
check("same candle fills and touches both stop and target = counted as loss (worst case)", tracker.update([sig()], {"XAUUSD": cs3})[0]["status"] == "lost")
cs4 = [candle(300, 102, 103.5, 101.5, 103)]
check("target reached without ever filling = cancelled, not a win", tracker.update([sig()], {"XAUUSD": cs4})[0]["status"] == "cancelled")

# ---- risk rules
cfg = C.SYMBOLS["XAUUSD"]; m5 = synth(30); ctx = Ctx("XAUUSD", cfg, htf_from(m5) | {"M5": m5})
big = strategies.setup("T", 1, ctx.price, ctx.price - 8.0, "M15", "scalp", ["n"], "market")
f, why = engine.finalize(ctx, big, 5, [])
check("gold stop of $8 (80 pips) is rejected by the 50-pip cap", f is None and "pip cap" in why)
ok = strategies.setup("T", 1, ctx.price, ctx.price - 2.0, "M15", "scalp", ["n"], "market")
f, why = engine.finalize(ctx, ok, 5, [])
check("accepted signal always has reward >= 1:3 (or is blocked)", (f is None and "blocked" in why) or (f and f["rr"] >= 3))

# ---- CRT detector on hand-made candles
base = htf_from(synth(30)); h1 = base["H1"]
t = h1[-1]["t"]; hi, lo = 2000.0, 1990.0
h1[-2] = candle(t - 3600, 1995, hi, lo, 1996); h1[-1] = candle(t, 1996, 1997, 1988, 1994)
ctx = Ctx("XAUUSD", cfg, base | {"M5": synth(30)})
r = strategies.crt(ctx)
check("CRT: sweep below previous low + close back inside = BUY toward previous high", any(x["dir"] == 1 and x["tf"] == "H1" and x["target"] == hi for x in r))

# ---- whole engine and runner on made-up data (no network)
m5 = synth(60, seed=5); cand = htf_from(m5) | {"M5": m5}
with tempfile.TemporaryDirectory() as td:
    run.DATA = td
    c1 = {"XAUUSD": cand, "BTCUSD": cand}
    C.ENABLED[:] = ["XAUUSD"]
    run.main(c1); out = json.load(open(os.path.join(td, "signals.json")))
    check("runner writes signals.json + stats.json", "signals" in out and os.path.exists(os.path.join(td, "stats.json")))
    for s in out["signals"]:
        check(f"signal {s['id']} obeys 1:3 and 50-pip rules and has reasons", s["rr"] >= 3 and (s["sl_pips"] or 0) <= 50 and len(s["reasons"]) >= 3)
print("backtest smoke test (made-up data, small):")
m5 = synth(70, seed=9)
sigs = backtest.run("XAUUSD", m5, None, step=6, start_bars=2500)
print("  signals:", len(sigs), tracker.stats(sigs)["all"])
check("backtest runs end to end", isinstance(sigs, list))
print("ALL TESTS PASSED")
