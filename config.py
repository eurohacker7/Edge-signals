"""Settings you can change. Everything the engine decides is controlled from here."""
SYMBOLS = {
    # name: provider, provider symbol, pip size (price distance of 1 pip), market type
    "XAUUSD": {"provider": "oanda",   "code": "XAU_USD", "pip": 0.10, "kind": "forex"},
    "BTCUSD": {"provider": "binance", "code": "BTCUSDT", "pip": 1.0,  "kind": "crypto"},
}
ENABLED = ["XAUUSD", "BTCUSD"]

MIN_RR = 3.0                # minimum reward : risk (1:3)
MAX_SL_PIPS = {"XAUUSD": 50}          # 50 pips = $5.00 on gold
MAX_SL_PCT = {"scalp": 0.8, "intraday": 1.5, "swing": 2.5}   # for BTC, % of price
MIN_BIAS = 2.0              # higher-timeframe agreement needed (max 6)
MIN_SCORE = 8.0             # publish threshold
WEEKDAY_BTC_EXTRA = 2.0     # BTC needs a higher score Mon-Fri (gold has priority)
MAX_SIGNALS_PER_DAY = 10
EXPIRY_HOURS = {"scalp": 3, "intraday": 12, "swing": 36}
TF_BARS = {"M1": 300, "M5": 600, "M15": 500, "H1": 400, "H4": 300, "D": 300, "W": 150, "M": 60}
BIAS_TFS = [("M", 1.0), ("W", 1.0), ("D", 1.5), ("H4", 1.5), ("H1", 1.0)]
