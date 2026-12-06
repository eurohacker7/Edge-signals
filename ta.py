"""Small technical-analysis toolbox. Candles are dicts: t (open time, epoch seconds), o, h, l, c, v."""
import datetime as dt

TF_SECONDS = {"M1": 60, "M5": 300, "M15": 900, "H1": 3600, "H4": 14400, "D": 86400, "W": 604800, "M": 2592000}


def atr(c, n=14):
    if len(c) < n + 1:
        return None
    trs = []
    for i in range(1, len(c)):
        trs.append(max(c[i]["h"] - c[i]["l"], abs(c[i]["h"] - c[i - 1]["c"]), abs(c[i]["l"] - c[i - 1]["c"])))
    a = sum(trs[:n]) / n
    for t in trs[n:]:
        a = (a * (n - 1) + t) / n
    return a


def ema(vals, n):
    if not vals:
        return []
    k = 2 / (n + 1)
    out = [vals[0]]
    for v in vals[1:]:
        out.append(v * k + out[-1] * (1 - k))
    return out


def adx(c, n=14):
    if len(c) < n * 2 + 1:
        return None
    tr, pdm, mdm = [], [], []
    for i in range(1, len(c)):
        up = c[i]["h"] - c[i - 1]["h"]
        dn = c[i - 1]["l"] - c[i]["l"]
        pdm.append(up if up > dn and up > 0 else 0)
        mdm.append(dn if dn > up and dn > 0 else 0)
        tr.append(max(c[i]["h"] - c[i]["l"], abs(c[i]["h"] - c[i - 1]["c"]), abs(c[i]["l"] - c[i - 1]["c"])))
    str_, sp, sm = sum(tr[:n]), sum(pdm[:n]), sum(mdm[:n])
    dxs = []
    for i in range(n, len(tr)):
        str_ = str_ - str_ / n + tr[i]
        sp = sp - sp / n + pdm[i]
        sm = sm - sm / n + mdm[i]
        if str_ == 0:
            continue
        pdi, mdi = 100 * sp / str_, 100 * sm / str_
        dxs.append(100 * abs(pdi - mdi) / (pdi + mdi) if pdi + mdi else 0)
    if len(dxs) < n:
        return None
    a = sum(dxs[:n]) / n
    for d in dxs[n:]:
        a = (a * (n - 1) + d) / n
    return a


def swings(c, left=2, right=2):
    """Confirmed swing highs/lows. Returns list of dicts {i, type 'H'|'L', price}."""
    out = []
    for i in range(left, len(c) - right):
        hi, lo = c[i]["h"], c[i]["l"]
        if all(hi > c[j]["h"] for j in range(i - left, i)) and all(hi >= c[j]["h"] for j in range(i + 1, i + right + 1)):
            out.append({"i": i, "type": "H", "price": hi})
        if all(lo < c[j]["l"] for j in range(i - left, i)) and all(lo <= c[j]["l"] for j in range(i + 1, i + right + 1)):
            out.append({"i": i, "type": "L", "price": lo})
    return sorted(out, key=lambda s: s["i"])


def trend(c):
    """+1 up, -1 down, 0 unclear, from market structure on this timeframe."""
    if len(c) < 12:
        return 0
    sw = swings(c, 2, 2)
    hs = [s for s in sw if s["type"] == "H"][-2:]
    ls = [s for s in sw if s["type"] == "L"][-2:]
    if len(hs) < 2 or len(ls) < 2:
        return 0
    last = c[-1]["c"]
    if hs[1]["price"] > hs[0]["price"] and ls[1]["price"] > ls[0]["price"]:
        return 1
    if hs[1]["price"] < hs[0]["price"] and ls[1]["price"] < ls[0]["price"]:
        return -1
    if last > hs[1]["price"]:
        return 1
    if last < ls[1]["price"]:
        return -1
    return 0


def fvgs(c, start=2):
    """Fair value gaps (3-candle imbalances). {i (middle candle index), dir, lo, hi, filled}"""
    out = []
    for i in range(max(start, 2), len(c)):
        a, b = c[i - 2], c[i]
        if a["h"] < b["l"]:
            z = {"i": i - 1, "dir": 1, "lo": a["h"], "hi": b["l"]}
        elif a["l"] > b["h"]:
            z = {"i": i - 1, "dir": -1, "lo": b["h"], "hi": a["l"]}
        else:
            continue
        z["filled"] = any((c[j]["l"] <= z["lo"] if z["dir"] == 1 else c[j]["h"] >= z["hi"]) for j in range(i + 1, len(c)))
        out.append(z)
    return out


def utc(t):
    return dt.datetime.fromtimestamp(t, dt.timezone.utc)


def resample(c5, tf):
    """Build higher-timeframe candles out of 5-minute candles (used by the backtester)."""
    out, cur, key = [], None, None
    for x in c5:
        d = utc(x["t"])
        if tf == "M":
            k = (d.year, d.month)
            start = int(dt.datetime(d.year, d.month, 1, tzinfo=dt.timezone.utc).timestamp())
        elif tf == "W":
            start = ((x["t"] // 86400 + 3) // 7 * 7 - 3) * 86400
            k = start
        else:
            sec = TF_SECONDS[tf]
            start = x["t"] - x["t"] % sec
            k = start
        if k != key:
            if cur:
                out.append(cur)
            cur = {"t": start, "o": x["o"], "h": x["h"], "l": x["l"], "c": x["c"], "v": x.get("v", 0)}
            key = k
        else:
            cur["h"] = max(cur["h"], x["h"])
            cur["l"] = min(cur["l"], x["l"])
            cur["c"] = x["c"]
            cur["v"] += x.get("v", 0)
    if cur:
        out.append(cur)
    return out


def tf_end(c_t, tf):
    """Close time of a candle that opened at c_t."""
    if tf == "M":
        d = utc(c_t)
        y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
        return int(dt.datetime(y, m, 1, tzinfo=dt.timezone.utc).timestamp())
    return c_t + TF_SECONDS[tf]
