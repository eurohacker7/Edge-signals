"""Follows every signal after it is published: filled? target hit? stop hit? Builds honest statistics."""
import config as C


def update(signals, m5_by_symbol):
    """Advance each pending/open signal using closed 5-minute candles. Worst case is assumed when
    one candle touches both stop and target (counts as a loss)."""
    for s in signals:
        if s["status"] not in ("pending", "open") or s.get("source") != "engine":
            continue
        c = m5_by_symbol.get(s["symbol"], [])
        d = 1 if s["dir"] == "BUY" else -1
        first = True
        for x in c:
            if x["t"] < s["created"]:
                continue
            if s["status"] == "pending":
                if x["t"] >= s["expires"]:
                    s["status"] = "expired"
                    break
                stop_first = (x["l"] <= s["sl"]) if d == 1 else (x["h"] >= s["sl"])
                tp_first = (x["h"] >= s["tp"]) if d == 1 else (x["l"] <= s["tp"])
                touched = x["l"] <= s["entry"] <= x["h"]
                if touched:
                    s["status"] = "open"
                    s["filled_at"] = x["t"]
                    if stop_first:
                        _close(s, "lost", x["t"])
                        break
                    continue
                if stop_first or tp_first:
                    s["status"] = "cancelled"       # price left without ever filling the entry
                    break
            else:
                if first and s["order"] == "market":
                    s.setdefault("filled_at", s["created"])
                first = False
                hit_sl = (x["l"] <= s["sl"]) if d == 1 else (x["h"] >= s["sl"])
                hit_tp = (x["h"] >= s["tp"]) if d == 1 else (x["l"] <= s["tp"])
                if hit_sl:
                    _close(s, "lost", x["t"])
                    break
                if hit_tp:
                    _close(s, "won", x["t"])
                    break
                if x["t"] >= s["expires"] + 12 * 3600:
                    _close(s, "timeout", x["t"], s["entry"])
                    break
    return signals


def _close(s, status, t, price=None):
    s["status"] = status
    s["closed_at"] = t
    base = s["rr"] if status == "won" else (-1.0 if status == "lost" else 0.0)
    risk = abs(s["entry"] - s["sl"]) or 1e-9
    cost = C.COST.get(s["symbol"], 0.0) / risk if status in ("won", "lost") else 0.0
    s["r"] = round(base - cost, 2)


def stats(signals):
    done = [s for s in signals if s["status"] in ("won", "lost") and s.get("source") == "engine"]
    def pack(rows):
        w = sum(1 for s in rows if s["status"] == "won")
        n = len(rows)
        return {"trades": n, "wins": w, "losses": n - w, "win_rate": round(100 * w / n, 1) if n else None,
                "avg_r": round(sum(s["r"] for s in rows) / n, 2) if n else None, "total_r": round(sum(s["r"] for s in rows), 1)}
    out = {"all": pack(done), "by_symbol": {}, "by_strategy": {}, "by_horizon": {}}
    for s in done:
        out["by_symbol"].setdefault(s["symbol"], []).append(s)
        out["by_horizon"].setdefault(s["horizon"], []).append(s)
        for st in s["strategies"]:
            out["by_strategy"].setdefault(st, []).append(s)
    for k in ("by_symbol", "by_strategy", "by_horizon"):
        out[k] = {n: pack(r) for n, r in out[k].items()}
    out["unfilled"] = sum(1 for s in signals if s["status"] in ("expired", "cancelled"))
    return out
