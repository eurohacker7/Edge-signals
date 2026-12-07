"""One engine pass. GitHub Actions runs this every 5 minutes:  python run.py"""
import calendar
import datetime as dt
import json
import os
import sys
import time

import config as C
import feeds, engine, tracker

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data")
NEWS_FILE = os.path.join(ROOT, "news.json")


def load(name, default):
    try:
        with open(os.path.join(DATA, name)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save(name, obj):
    os.makedirs(DATA, exist_ok=True)
    tmp = os.path.join(DATA, name + ".tmp")
    with open(tmp, "w") as f:
        json.dump(obj, f, indent=1)
    os.replace(tmp, os.path.join(DATA, name))


def parse_news(rows):
    out = []
    for r in rows:
        try:
            t = calendar.timegm(dt.datetime.strptime(r["time"], "%Y-%m-%dT%H:%M:%SZ").timetuple())
            out.append({"t": t, "title": r.get("title", "News"), "impact": r.get("impact", "high").lower(), "currency": r.get("currency", "USD")})
        except (KeyError, ValueError):
            continue
    return out


def main(candles_override=None):
    signals = load("signals.json", {"signals": []})["signals"] if isinstance(load("signals.json", {}), dict) else []
    manual = [s for s in signals if s.get("source") != "engine"]
    try:
        news = parse_news(json.load(open(NEWS_FILE)))
    except (OSError, ValueError):
        news = []
    market, errors, new_all = {}, {}, []
    now = int(time.time())
    for sym in C.ENABLED:
        try:
            candles = candles_override[sym] if candles_override else feeds.fetch_all(sym)
        except Exception as e:
            errors[sym] = str(e)
            continue
        tracker.update(signals, {sym: candles["M5"]})
        now = candles["M5"][-1]["t"] + 300
        b, parts = engine.bias(candles)
        market[sym] = {"price": candles["M5"][-1]["c"], "bias": b, "bias_parts": {tf: t for tf, t in parts}, "as_of": now}
        today0 = now - now % 86400
        made_today = sum(1 for s in signals if s.get("source") == "engine" and s["created"] >= today0)
        room = C.MAX_SIGNALS_PER_DAY - made_today
        if room <= 0:
            continue
        open_s = [s for s in signals if s["symbol"] == sym and s["status"] in ("pending", "open")]
        recent = [s for s in signals if s["symbol"] == sym and s["created"] > now - 6 * 3600]
        fresh, why = engine.analyze(sym, C.SYMBOLS[sym], candles, news, open_s, recent)
        market[sym]["why_none"] = why
        fresh = fresh[:room]
        signals += fresh
        new_all += fresh
    signals = [s for s in signals if now - s["created"] < 45 * 86400][-600:]
    upcoming = [{"time": e["t"], "title": e["title"], "impact": e["impact"]} for e in news if now - 1800 <= e["t"] <= now + 36 * 3600]
    save("signals.json", {"updated": now, "signals": signals, "market": market, "upcoming_news": upcoming, "errors": errors})
    save("stats.json", tracker.stats(signals))
    print(f"{len(new_all)} new signal(s); errors: {errors or 'none'}")
    return new_all


if __name__ == "__main__":
    main()
