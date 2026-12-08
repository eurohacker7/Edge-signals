"""Top-down analysis, risk rules, scoring and the written reason for every signal."""
import datetime as dt
import hashlib

import config as C
import ta
from strategies import ALL, Ctx, fmt, msnr_levels

TF_NAMES = {"M": "Monthly", "W": "Weekly", "D": "Daily", "H4": "4-hour", "H1": "1-hour"}


def bias(candles):
    """Monthly -> 1-hour structure. Returns (score, per-timeframe list). Score is -6..+6."""
    score, parts = 0.0, []
    for tf, w in C.BIAS_TFS:
        c = candles.get(tf)
        t = ta.trend(c) if c else 0
        score += t * w
        parts.append((tf, t))
    return score, parts


def bias_text(parts, d):
    word = {1: "bullish", -1: "bearish", 0: "unclear"}
    agree = sum(1 for _, t in parts if t == d)
    lines = ", ".join(f"{TF_NAMES[tf]} {word[t]}" for tf, t in parts)
    return f"Top-down bias: {lines} ({agree} of {len(parts)} timeframes agree with this trade)."


def market_open(sym, now, cfg):
    d = dt.datetime.fromtimestamp(now, dt.timezone.utc)
    if cfg["kind"] != "forex":
        return True
    wd, h = d.weekday(), d.hour
    if wd == 5 or (wd == 4 and h >= 21) or (wd == 6 and h < 22):
        return False
    return True


def find_target(ctx, s):
    """Next obstacle in the trade direction. Used both as the profit target and as the 'path is clear' test."""
    d, e = s["dir"], s["entry"]
    obstacles = []
    for tf in ("H1", "H4"):
        c = ctx.c.get(tf, [])
        for sw in ta.swings(c[-150:], 2, 2):
            if (sw["type"] == "H" and d == 1 and sw["price"] > e) or (sw["type"] == "L" and d == -1 and sw["price"] < e):
                obstacles.append((sw["price"], f"{tf} swing {'high' if d == 1 else 'low'}"))
    for tf in ("D", "W"):
        c = ctx.c.get(tf, [])
        if len(c) > 30:
            for L in msnr_levels(c[-150:], tf):
                if L["fresh"] and ((d == 1 and L["p"] > e) or (d == -1 and L["p"] < e)):
                    obstacles.append((L["p"], f"fresh {tf} MSNR level"))
    obstacles.sort(key=lambda o: (o[0] - e) * d)
    return obstacles


def finalize(ctx, s, bscore, bparts):
    """Turn a raw setup into a full signal, or return (None, why_rejected)."""
    MINRR = C.RULES.get(ctx.sym, {}).get("min_rr", C.MIN_RR)
    d, e, sl = s["dir"], s["entry"], s["sl"]
    risk = (e - sl) * d
    if risk <= 0:
        return None, "stop on wrong side"
    # --- stop-loss floor (a very tight stop is noise and is eaten by the spread)
    if ctx.sym in C.MIN_SL_PIPS and risk / ctx.pip < C.MIN_SL_PIPS[ctx.sym]:
        return None, "stop too tight"
    if ctx.sym not in C.MIN_SL_PIPS and risk / e * 100 < C.MIN_SL_PCT:
        return None, "stop too tight"
    # --- stop-loss caps
    if ctx.sym in C.MAX_SL_PIPS and risk / ctx.pip > C.MAX_SL_PIPS[ctx.sym]:
        return None, f"stop {risk / ctx.pip:.0f} pips is above the {C.MAX_SL_PIPS[ctx.sym]} pip cap"
    if ctx.sym not in C.MAX_SL_PIPS and risk / e * 100 > C.MAX_SL_PCT[s["horizon"]]:
        return None, "stop too wide for this horizon"
    # --- entry must still be reachable and not already run away
    if abs(e - ctx.price) > 2.5 * ctx.atr15 and s["order"] == "limit":
        return None, "entry too far from price"
    if s["order"] == "limit" and (ctx.price - e) * d < 0 - 0.2 * ctx.atr15:
        return None, "price already past entry"
    # --- take profit: structure target must give >= 1:3, otherwise 1:3 provided the path is clear
    obstacles = find_target(ctx, s)
    min_tp = e + d * MINRR * risk
    first = obstacles[0] if obstacles else None
    target_note = ""
    if s.get("target") is not None and (s["target"] - e) * d >= MINRR * risk:
        tp, target_note = s["target"], "the opposite side of the range / liquidity"
    elif first and (first[0] - e) * d < MINRR * risk:
        return None, f"path blocked by {first[1]} before 1:{MINRR:.0f}"
    else:
        tp = min_tp
        target_note = f"1:{MINRR:.0f} with a clear path"
        far = [o for o in obstacles if (o[0] - e) * d >= MINRR * risk]
        if far:
            tp, target_note = far[0][0], f"the {far[0][1]} at {fmt(far[0][0])}"
    rr = abs(tp - e) / risk
    s = dict(s, tp=tp, rr=rr, risk=risk, target_note=target_note)
    return s, ""


def analyze(sym, cfg, candles, news=None, open_signals=(), recent_signals=(), now_override=None):
    """Return (new_signals, rejected_count_by_reason)."""
    ctx = Ctx(sym, cfg, candles, news)
    if not market_open(sym, ctx.now, cfg) or ctx.atr15 == 0:
        return [], {}
    rule = C.RULES.get(sym, {})
    if "hours" in rule:
        h = dt.datetime.fromtimestamp(ctx.now, dt.timezone.utc).hour
        if not rule["hours"][0] <= h < rule["hours"][1]:
            return [], {"outside the trading session": 1}
    bscore, bparts = bias(candles)
    raw = []
    for fn in ALL:
        try:
            raw += fn(ctx)
        except (IndexError, ZeroDivisionError, ValueError):
            continue
    rejected = {"setups found": len(raw)}
    good = []
    for s in raw:
        if bscore * s["dir"] < rule.get("min_bias", C.MIN_BIAS):
            rejected["against higher-timeframe bias"] = rejected.get("against higher-timeframe bias", 0) + 1
            continue
        f, why = finalize(ctx, s, bscore, bparts)
        if f is None:
            key = "stop too wide" if "pip cap" in why or "too wide" in why else ("path blocked" if why.startswith("path blocked") else why)
            rejected[key] = rejected.get(key, 0) + 1
            continue
        good.append(f)
    # ---- confluence: other strategies pointing the same way near the same price
    signals = []
    for s in good:
        mates = [o for o in good if o is not s and o["dir"] == s["dir"] and o["strategy"] != s["strategy"]
                 and abs(o["entry"] - s["entry"]) <= 1.2 * ctx.atr15]
        strategies = sorted({s["strategy"]} | {o["strategy"] for o in mates})
        # score = how many higher timeframes agree (max 6) + 2 for the setup + 2 for each extra strategy agreeing (+1 for 1:4 or better)
        score = bscore * s["dir"] + 2 + 2 * len(strategies[1:]) + (1 if s["rr"] >= 4 else 0)
        wd = dt.datetime.fromtimestamp(ctx.now, dt.timezone.utc).weekday()
        need = rule.get("min_score", C.MIN_SCORE) + (C.WEEKDAY_BTC_EXTRA if (sym == "BTCUSD" and wd < 5) else 0)
        if score < need:
            rejected["score too low"] = rejected.get("score too low", 0) + 1
            continue
        nd = 5 if cfg["pip"] <= 0.0001 else (3 if cfg["kind"] == "forex" and cfg["pip"] == 0.01 else 2)
        reasons = [bias_text(bparts, s["dir"])]
        reasons += s["notes"]
        for o in mates:
            reasons.append(f"Confluence: {o['strategy']} agrees. " + o["notes"][0].split(": ", 1)[-1])
        reasons.append(f"Risk: stop {fmt(s['risk'])} ({s['risk'] / ctx.pip:.0f} pips) vs target {fmt(abs(s['tp'] - s['entry']))} ({abs(s['tp'] - s['entry']) / ctx.pip:.0f} pips) = 1:{s['rr']:.1f}. Target is {s['target_note']}.")
        grade = "A" if score >= 11 else "B" if score >= 9.5 else "C"
        sid = hashlib.sha1(f"{sym}{s['dir']}{s['tf']}{round(s['entry'], 1)}{ctx.now // 900}".encode()).hexdigest()[:10]
        signals.append({
            "id": sid, "symbol": sym, "dir": "BUY" if s["dir"] == 1 else "SELL", "horizon": s["horizon"], "tf": s["tf"],
            "strategies": strategies, "order": s["order"], "entry": round(s["entry"], nd), "sl": round(s["sl"], nd), "tp": round(s["tp"], nd),
            "rr": round(s["rr"], 2), "sl_pips": round(s["risk"] / ctx.pip, 1) if cfg["kind"] == "forex" else None,
            "tp_pips": round(abs(s["tp"] - s["entry"]) / ctx.pip, 1) if cfg["kind"] == "forex" else None,
            "score": round(score, 1), "bias": round(bscore * s["dir"], 1), "grade": grade, "reasons": reasons, "created": ctx.now,
            "expires": ctx.now + C.EXPIRY_HOURS[s["horizon"]] * 3600, "status": "open" if s["order"] == "market" else "pending",
            "source": "engine", "news": s["strategy"] == "News pullback",
        })
    # best one per direction cluster, skip anything we already published
    signals.sort(key=lambda x: -x["score"])
    final = []
    known = list(open_signals) + list(recent_signals)
    for s in signals:
        dup = any(k["symbol"] == s["symbol"] and k["dir"] == s["dir"] and abs(k["entry"] - s["entry"]) <= ctx.atr15
                  and (k["status"] in ("pending", "open") or ctx.now - k["created"] < 4 * 3600) for k in known + final)
        if not dup:
            final.append(s)
    return final, rejected
