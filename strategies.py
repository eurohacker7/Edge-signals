"""The strategy detectors. Each takes a Ctx and returns a list of setups (dicts).

A setup says: strategy, direction (+1 buy / -1 sell), entry, stop-loss, how the order is
placed (market / limit), the timeframe, and plain-language notes that become the written reason.
The engine later adds the take-profit, checks risk:reward, bias and confluence.
"""
import datetime as dt
from zoneinfo import ZoneInfo

import ta

NY = ZoneInfo("America/New_York")


class Ctx:
    def __init__(self, sym, cfg, candles, news=None):
        self.sym, self.cfg, self.c, self.news = sym, cfg, candles, news or []
        self.pip = cfg["pip"]
        m5 = candles["M5"]
        self.now = m5[-1]["t"] + 300                      # moment the last 5-minute candle closed
        self.price = m5[-1]["c"]
        self.atr5 = ta.atr(m5) or 0
        self.atr15 = ta.atr(candles["M15"]) or self.atr5 * 1.7
        self.buf = max(0.15 * self.atr15, 3 * self.pip if cfg["kind"] == "forex" else 0)

    def ny(self, t=None):
        return dt.datetime.fromtimestamp(self.now if t is None else t, NY)


def setup(strategy, d, entry, sl, tf, horizon, notes, order="limit", target=None):
    return {"strategy": strategy, "dir": d, "entry": entry, "sl": sl, "tf": tf, "horizon": horizon,
            "notes": notes, "order": order, "target": target}


def fmt(x):
    a = abs(x)
    return f"{x:,.5f}" if a < 10 else (f"{x:,.3f}" if a < 500 else f"{x:,.2f}")


def rejection(c, d):
    """Last candle rejected a level: long tail against the move and close back with the trade direction."""
    rng = c["h"] - c["l"]
    if rng <= 0:
        return False
    if d == 1:
        return (min(c["o"], c["c"]) - c["l"]) / rng >= 0.4 and c["c"] > c["o"]
    return (c["h"] - max(c["o"], c["c"])) / rng >= 0.4 and c["c"] < c["o"]


def engulfing(p, c, d):
    if d == 1:
        return c["c"] > c["o"] and p["c"] < p["o"] and c["c"] >= p["o"] and c["o"] <= p["c"]
    return c["c"] < c["o"] and p["c"] > p["o"] and c["c"] <= p["o"] and c["o"] >= p["c"]


# ---------------------------------------------------------------- MSNR (Malaysian support & resistance)
def msnr_levels(c, tf):
    """A-levels (peaks of the closing-price line), V-levels (valleys) and gap levels, with freshness."""
    lv = []
    for i in range(1, len(c) - 1):
        if c[i]["c"] > c[i - 1]["c"] and c[i]["c"] > c[i + 1]["c"]:
            lv.append({"p": c[i]["c"], "kind": "A", "i": i})
        elif c[i]["c"] < c[i - 1]["c"] and c[i]["c"] < c[i + 1]["c"]:
            lv.append({"p": c[i]["c"], "kind": "V", "i": i})
    for i in range(1, len(c)):
        a, b = c[i - 1], c[i]
        same = (a["c"] > a["o"]) == (b["c"] > b["o"])
        if same and abs(b["o"] - a["c"]) > 1e-9:
            lv.append({"p": a["c"], "kind": "G", "i": i})
    for L in lv:
        fresh = True
        for j in range(L["i"] + 1, len(c)):
            x = c[j]
            prev_close = c[j - 1]["c"]
            if (prev_close - L["p"]) * (x["c"] - L["p"]) < 0:       # a body closed through it
                fresh = True
            elif x["l"] <= L["p"] <= x["h"]:                          # a wick touched it
                fresh = False
        L["fresh"], L["tf"] = fresh, tf
    return lv


def msnr(ctx):
    out = []
    m15 = ctx.c["M15"]
    if len(m15) < 3:
        return out
    last, prev = m15[-1], m15[-2]
    for tf, drop_last in (("D", 0), ("W", 0), ("H4", 1)):
        c = ctx.c.get(tf, [])
        c = c[:-drop_last] if drop_last else c
        if len(c) < 30:
            continue
        for L in msnr_levels(c[-150:], tf):
            if not L["fresh"]:
                continue
            p = L["p"]
            near = abs(last["h"] - p) <= 0.6 * ctx.atr15 or abs(last["l"] - p) <= 0.6 * ctx.atr15
            if not near:
                continue
            name = {"A": "A-level (resistance)", "V": "V-level (support)", "G": "gap level"}[L["kind"]]
            # sell reaction from a level above price / buy reaction from a level below
            if last["h"] >= p - 0.2 * ctx.atr15 and last["c"] < p and (rejection(last, -1) or engulfing(prev, last, -1)):
                sl = max(last["h"], prev["h"]) + ctx.buf
                out.append(setup("MSNR", -1, ctx.price, sl, "M15", "scalp",
                                 [f"MSNR: fresh {tf} {name} at {fmt(p)} was not touched by any wick before. "
                                  f"Price reacted down from it on M15 (rejection candle)."], "market"))
            if last["l"] <= p + 0.2 * ctx.atr15 and last["c"] > p and (rejection(last, 1) or engulfing(prev, last, 1)):
                sl = min(last["l"], prev["l"]) - ctx.buf
                out.append(setup("MSNR", 1, ctx.price, sl, "M15", "scalp",
                                 [f"MSNR: fresh {tf} {name} at {fmt(p)} was not touched by any wick before. "
                                  f"Price reacted up from it on M15 (rejection candle)."], "market"))
    return out


# ---------------------------------------------------------------- VWAP bounce
def vwap_bounce(ctx):
    m5 = ctx.c["M5"]
    day0 = ctx.now - ctx.now % 86400
    today = [x for x in m5 if x["t"] >= day0]
    if len(today) < 30:
        return []
    num = den = 0.0
    vw = []
    for x in today:
        tp = (x["h"] + x["l"] + x["c"]) / 3
        v = x.get("v") or 1
        num += tp * v
        den += v
        vw.append(num / den)
    h1 = ctx.c["H1"]
    closes = [x["c"] for x in h1]
    e20, e50 = ta.ema(closes, 20)[-1], ta.ema(closes, 50)[-1]
    out = []
    w = 6
    for d in (1, -1):
        if d == 1 and not (e20 > e50 and closes[-1] > e50):
            continue
        if d == -1 and not (e20 < e50 and closes[-1] < e50):
            continue
        for k in range(len(today) - w, len(today) - 1):
            x, v = today[k], vw[k]
            touched = x["l"] <= v <= x["h"]
            held = x["c"] > v if d == 1 else x["c"] < v
            if touched and held and rejection(x, d) and (today[-1]["c"] - vw[-1]) * d > 0:
                recent = today[-w:]
                sl = (min(y["l"] for y in recent) - ctx.buf) if d == 1 else (max(y["h"] for y in recent) + ctx.buf)
                side = "above" if d == 1 else "below"
                out.append(setup("VWAP bounce", d, ctx.price, sl, "M5", "scalp",
                                 [f"VWAP bounce: H1 trend is {'up' if d == 1 else 'down'} (EMA20 {'>' if d == 1 else '<'} EMA50). "
                                  f"Price pulled back to today's VWAP ({fmt(vw[-1])}), rejected it and closed back {side} it."], "market"))
                break
    return out


# ---------------------------------------------------------------- Judas swing (Asia range fake-out at London open)
def judas(ctx):
    m5 = ctx.c["M5"]
    day0 = ctx.now - ctx.now % 86400
    hh = (ctx.now - day0) / 3600
    if not (7 <= hh <= 11):
        return []
    asia = [x for x in m5 if day0 <= x["t"] < day0 + 6 * 3600]
    win = [x for x in m5 if day0 + 7 * 3600 <= x["t"]]
    if len(asia) < 40 or len(win) < 3:
        return []
    hi, lo = max(x["h"] for x in asia), min(x["l"] for x in asia)
    out = []
    swept_hi = [x for x in win if x["h"] > hi]
    swept_lo = [x for x in win if x["l"] < lo]
    last3 = win[-3:]
    if swept_hi and win[-1]["c"] < hi and any(x["c"] < hi for x in last3) and not swept_lo:
        ext = max(x["h"] for x in swept_hi)
        out.append(setup("Judas swing", -1, ctx.price, ext + ctx.buf, "M5", "scalp",
                         [f"Judas swing: price spiked above the Asia high ({fmt(hi)}) after London opened, "
                          f"took the stops, then closed back inside the range. Expecting the real move down toward the Asia low ({fmt(lo)})."],
                         "market", target=lo))
    if swept_lo and win[-1]["c"] > lo and any(x["c"] > lo for x in last3) and not swept_hi:
        ext = min(x["l"] for x in swept_lo)
        out.append(setup("Judas swing", 1, ctx.price, ext - ctx.buf, "M5", "scalp",
                         [f"Judas swing: price dipped below the Asia low ({fmt(lo)}) after London opened, "
                          f"took the stops, then closed back inside the range. Expecting the real move up toward the Asia high ({fmt(hi)})."],
                         "market", target=hi))
    return out


# ---------------------------------------------------------------- Silver Bullet (10:00-11:00 New York)
def silver_bullet(ctx):
    t = ctx.ny()
    if t.weekday() > 4 and ctx.cfg["kind"] == "forex":
        return []
    mins = t.hour * 60 + t.minute
    if not (10 * 60 <= mins <= 11 * 60 + 5):
        return []
    m5 = ctx.c["M5"]
    start = int(t.replace(hour=10, minute=0, second=0, microsecond=0).timestamp())
    pre = [x for x in m5 if start - 3 * 3600 <= x["t"] < start]
    win = [x for x in m5 if x["t"] >= start]
    if len(pre) < 20 or len(win) < 3:
        return []
    ph, pl = max(x["h"] for x in pre), min(x["l"] for x in pre)
    out = []
    zones = [z for z in ta.fvgs(win, start=2) if not z["filled"]]
    for d, level in ((-1, ph), (1, pl)):
        sweep = [(i, x) for i, x in enumerate(win) if (x["h"] > level if d == -1 else x["l"] < level)]
        if not sweep:
            continue
        si, sx = sweep[0]
        cand = [z for z in zones if z["dir"] == d and z["i"] >= si]
        if not cand:
            continue
        z = cand[-1]
        mid = (z["lo"] + z["hi"]) / 2
        ext = max(x["h"] for x in win[: z["i"] + 1]) if d == -1 else min(x["l"] for x in win[: z["i"] + 1])
        sl = ext + ctx.buf if d == -1 else ext - ctx.buf
        what = "highs" if d == -1 else "lows"
        out.append(setup("Silver Bullet", d, mid, sl, "M5", "scalp",
                         [f"Silver Bullet (10-11am New York): price swept the pre-10am {what} at {fmt(level)}, then moved away fast "
                          f"leaving a fair value gap {fmt(z['lo'])}-{fmt(z['hi'])}. Entry is the middle of that gap; stop is beyond the sweep."],
                         "limit", target=pl if d == -1 else ph))
    return out


# ---------------------------------------------------------------- 30-minute opening-range breakout (09:30-10:00 New York)
def range_breakout(ctx):
    t = ctx.ny()
    if t.weekday() > 4:
        return []
    mins = t.hour * 60 + t.minute
    if not (10 * 60 <= mins <= 13 * 60):
        return []
    m5 = ctx.c["M5"]
    s = int(t.replace(hour=9, minute=30, second=0, microsecond=0).timestamp())
    rng = [x for x in m5 if s <= x["t"] < s + 1800]
    after = [x for x in m5 if x["t"] >= s + 1800]
    if len(rng) < 6 or len(after) < 2:
        return []
    hi, lo = max(x["h"] for x in rng), min(x["l"] for x in rng)
    size = hi - lo
    if size <= 0:
        return []
    out = []
    mid = (hi + lo) / 2
    up = [x for x in after if x["c"] > hi + 0.05 * size]
    dn = [x for x in after if x["c"] < lo - 0.05 * size]
    if up and not dn and after[-1]["c"] > hi:
        out.append(setup("30-min range breakout", 1, hi, mid - ctx.buf, "M5", "scalp",
                         [f"30-minute range breakout: the 9:30-10:00 New York range is {fmt(lo)}-{fmt(hi)}. Price closed above it. "
                          f"Entry is the retest of the range high; stop is below the middle of the range."], "limit"))
    if dn and not up and after[-1]["c"] < lo:
        out.append(setup("30-min range breakout", -1, lo, mid + ctx.buf, "M5", "scalp",
                         [f"30-minute range breakout: the 9:30-10:00 New York range is {fmt(lo)}-{fmt(hi)}. Price closed below it. "
                          f"Entry is the retest of the range low; stop is above the middle of the range."], "limit"))
    return out


# ---------------------------------------------------------------- CRT (candle range theory)
def crt(ctx):
    out = []
    for tf, horizon in (("H4", "swing"), ("H1", "intraday"), ("M15", "scalp")):
        c = ctx.c.get(tf, [])
        if len(c) < 5:
            continue
        c1, c2 = c[-2], c[-1]
        if c2["l"] < c1["l"] and c1["l"] < c2["c"] < c1["h"]:      # swept the low, closed back inside
            mid = (c2["l"] + c2["h"]) / 2
            entry, order = (mid, "limit") if ctx.price > mid else (ctx.price, "market")
            out.append(setup("CRT", 1, entry, c2["l"] - ctx.buf, tf, horizon,
                             [f"CRT on {tf}: the last {tf} candle swept below the previous candle's low ({fmt(c1['l'])}) and closed back inside its range. "
                              f"Expecting price to travel to the previous candle's high ({fmt(c1['h'])})."], order, target=c1["h"]))
        if c2["h"] > c1["h"] and c1["l"] < c2["c"] < c1["h"]:
            mid = (c2["l"] + c2["h"]) / 2
            entry, order = (mid, "limit") if ctx.price < mid else (ctx.price, "market")
            out.append(setup("CRT", -1, entry, c2["h"] + ctx.buf, tf, horizon,
                             [f"CRT on {tf}: the last {tf} candle swept above the previous candle's high ({fmt(c1['h'])}) and closed back inside its range. "
                              f"Expecting price to travel to the previous candle's low ({fmt(c1['l'])})."], order, target=c1["l"]))
    return out


# ---------------------------------------------------------------- Momentum
def momentum(ctx):
    out = []
    for tf, horizon in (("M15", "scalp"), ("H1", "intraday")):
        c = ctx.c[tf]
        if len(c) < 80:
            continue
        closes = [x["c"] for x in c]
        e9, e21, e50 = (ta.ema(closes, n) for n in (9, 21, 50))
        a = ta.adx(c)
        at = ta.atr(c)
        if a is None or at is None or a < 25:
            continue
        roc = closes[-1] - closes[-11]
        for d in (1, -1):
            aligned = (e9[-1] > e21[-1] > e50[-1]) if d == 1 else (e9[-1] < e21[-1] < e50[-1])
            if aligned and roc * d > 1.2 * at:
                sw = [s for s in ta.swings(c[-40:], 2, 2) if s["type"] == ("L" if d == 1 else "H")]
                base = (min(e50[-1], sw[-1]["price"]) if sw else e50[-1]) if d == 1 else (max(e50[-1], sw[-1]["price"]) if sw else e50[-1])
                sl = base - ctx.buf if d == 1 else base + ctx.buf
                entry = e21[-1]
                if (ctx.price - entry) * d < 0:
                    entry, order = ctx.price, "market"
                else:
                    order = "limit"
                out.append(setup("Momentum", d, entry, sl, tf, horizon,
                                 [f"Momentum on {tf}: EMA 9/21/50 stacked {'up' if d == 1 else 'down'}, ADX {a:.0f} (strong trend), "
                                  f"price moved {abs(roc):,.1f} over 10 candles ({abs(roc) / at:.1f}x ATR). Entry is the pullback to the EMA21."], order))
    return out


# ---------------------------------------------------------------- APA (advanced price action): break of structure + retest
def apa(ctx):
    out = []
    for tf, horizon in (("M15", "scalp"), ("H1", "intraday")):
        c = ctx.c[tf]
        if len(c) < 40:
            continue
        sw = ta.swings(c[:-2], 2, 2)
        last, prev = c[-1], c[-2]
        for d in (1, -1):
            pts = [s for s in sw if s["type"] == ("H" if d == 1 else "L") and s["i"] < len(c) - 4]
            if not pts:
                continue
            s = pts[-1]
            lvl = s["price"]
            broke = [j for j in range(s["i"] + 1, len(c) - 1) if (c[j]["c"] > lvl if d == 1 else c[j]["c"] < lvl)]
            if not broke or len(c) - 1 - broke[0] > 25:
                continue
            retest = (last["l"] <= lvl + 0.3 * ctx.atr15 and last["c"] > lvl) if d == 1 else (last["h"] >= lvl - 0.3 * ctx.atr15 and last["c"] < lvl)
            if retest and (rejection(last, d) or engulfing(prev, last, d)):
                seg = c[broke[0]:]
                sl = (min(x["l"] for x in seg[-6:]) - ctx.buf) if d == 1 else (max(x["h"] for x in seg[-6:]) + ctx.buf)
                out.append(setup("APA", d, ctx.price, sl, tf, horizon,
                                 [f"Advanced price action on {tf}: price broke the {'swing high' if d == 1 else 'swing low'} at {fmt(lvl)} "
                                  f"(break of structure), came back to retest it, and a {'bullish' if d == 1 else 'bearish'} confirmation candle closed."], "market"))
    return out


# ---------------------------------------------------------------- SLP (structure, liquidity, point of interest)
def slp(ctx):
    out = []
    for tf, horizon in (("M15", "scalp"), ("H1", "intraday")):
        c = ctx.c[tf]
        if len(c) < 50:
            continue
        sw = ta.swings(c, 2, 2)
        n = len(c)
        for d in (1, -1):
            typ = "L" if d == 1 else "H"
            for si in range(n - 12, n - 2):
                older = [s for s in sw if s["type"] == typ and s["i"] < si - 2]
                if not older:
                    continue
                L = older[-1]["price"]
                x = c[si]
                swept = (x["l"] < L and x["c"] > L) if d == 1 else (x["h"] > L and x["c"] < L)
                if not swept:
                    continue
                opp = [s for s in sw if s["type"] == ("H" if d == 1 else "L") and s["i"] < si]
                if not opp:
                    continue
                shift = opp[-1]["price"]
                after = c[si + 1:]
                if not any((y["c"] > shift if d == 1 else y["c"] < shift) for y in after):
                    continue
                zs = [z for z in ta.fvgs(c) if z["dir"] == d and z["i"] > si and not z["filled"]]
                if not zs:
                    continue
                z = zs[-1]
                mid = (z["lo"] + z["hi"]) / 2
                ext = min(x["l"], *(y["l"] for y in c[si:z["i"] + 1])) if d == 1 else max(x["h"], *(y["h"] for y in c[si:z["i"] + 1]))
                sl = ext - ctx.buf if d == 1 else ext + ctx.buf
                out.append(setup("SLP", d, mid, sl, tf, horizon,
                                 [f"SLP on {tf}: price swept the {'low' if d == 1 else 'high'} at {fmt(L)} (liquidity grab), then closed beyond "
                                  f"{fmt(shift)} (structure shift). Entry is the point of interest: the fair value gap {fmt(z['lo'])}-{fmt(z['hi'])}."], "limit"))
                break
    return out


# ---------------------------------------------------------------- News: trade the post-release move only with the bias
def news_pullback(ctx):
    out = []
    m5 = ctx.c["M5"]
    for ev in ctx.news:
        if ev.get("impact") != "high" or ev.get("currency", "USD") != "USD":
            continue
        age = ctx.now - ev["t"]
        if not (300 <= age <= 3600):
            continue
        seg = [x for x in m5 if x["t"] >= ev["t"]]
        pre = [x for x in m5 if x["t"] < ev["t"]]
        if len(seg) < 2 or not pre:
            continue
        o = pre[-1]["c"]
        hi, lo = max(x["h"] for x in seg), min(x["l"] for x in seg)
        up, dn = hi - o, o - lo
        d = 1 if up > dn else -1
        move = max(up, dn)
        if move < 1.5 * ctx.atr15:
            continue
        mid = hi - move / 2 if d == 1 else lo + move / 2
        sl = (lo - ctx.buf) if d == 1 else (hi + ctx.buf)
        out.append(setup("News pullback", d, mid, sl, "M5", "scalp",
                         [f"News: {ev.get('title', 'high-impact USD news')} moved price {move:,.1f} {'up' if d == 1 else 'down'} within "
                          f"{age // 60} minutes. The release speeds up the move the market was already making; entry is the 50% pullback of that burst."],
                         "limit"))
    return out


ALL = [msnr, vwap_bounce, judas, silver_bullet, range_breakout, crt, momentum, apa, slp, news_pullback]
