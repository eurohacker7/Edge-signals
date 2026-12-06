# Edge Strategy Rulebook (draft v1 for your review)

This is exactly what the engine does, in plain words. Each rule below is in the code. Tell me what to change and I will change it.

## 0. What this engine does and does not claim
- It looks for setups where several of your strategies agree with the higher-timeframe direction, then publishes entry, stop loss, take profit and a written reason.
- Every published signal is tracked until it hits its target or stop. Win rate and average result are shown publicly, computed from real outcomes.
- It does **not** promise 80 out of 100 wins or any profit. The win rate is measured, not claimed. Backtests use past prices and cannot predict the future.

## 1. Top-down bias (monthly down to 1-hour)
For each of Monthly, Weekly, Daily, 4-hour and 1-hour charts the engine reads market structure from swing points:
- Higher highs and higher lows = bullish (+1). Lower highs and lower lows = bearish (-1). Otherwise, a close beyond the latest swing point decides; if still unclear = 0.
- Weights: Monthly 1, Weekly 1, Daily 1.5, 4-hour 1.5, 1-hour 1. The total is the **bias score** (-6 to +6).
- A BUY needs a bias score of at least +2. A SELL needs at most -2. A setup against the bias is thrown away.
- Entries then come from the 15-minute, 5-minute and (for CRT) 4-hour and 1-hour charts.

## 2. Risk rules applied to every signal
1. Reward to risk must be at least **1:3**. The target is the structure target if that gives 1:3 or more; otherwise 1:3 exactly, but only if no 1-hour or 4-hour swing point and no fresh Daily or Weekly MSNR level blocks the path before 1:3. If the path is blocked, no signal.
2. **Gold (XAUUSD)**: stop loss at most **50 pips**. One pip is 0.10, so 50 pips is $5.00. (Please confirm this pip size.)
3. **Bitcoin (BTCUSD)**: no pips. Stop loss at most 0.8% of price for scalps, 1.5% intraday, 2.5% long-term.
4. A limit entry must be within 2.5x the 15-minute ATR of the current price and must not already be passed.
5. A signal whose stop is too wide for these limits is dropped. This is the main reason some days have fewer signals.

## 3. The strategies (what each one looks for)

### 3.1 MSNR (Malaysian support and resistance)
- Levels come from candle **closes** on the Daily, Weekly and 4-hour charts: **A-level** = a peak in the closing line (resistance), **V-level** = a valley (support), **gap level** = two same-colour candles with a gap between the first close and the second open.
- A level is **fresh** if no wick has touched it since it formed. A candle body closing through it makes it fresh again.
- Trigger: price reaches a fresh level (within 0.6 ATR of the 15-minute chart) and the last 15-minute candle rejects it (long tail, or engulfing). Sell from an A-level, buy from a V-level.
- Stop: beyond the reaction candle(s) plus a small buffer.

### 3.2 VWAP bounce
- Today's VWAP (from 00:00 UTC). The 1-hour trend must agree (EMA20 vs EMA50 and price side).
- Trigger: in the last 6 five-minute candles price touched VWAP, rejected it and the latest close is back on the trend side.
- Stop: beyond the pullback extreme plus buffer.

### 3.3 Judas swing
- Asia range = 00:00 to 06:00 UTC. Window = 07:00 to 11:00 UTC (London open).
- Trigger: price breaks the Asia high (or low) in the window, then closes back inside the range. Trade the opposite direction. Target: the other side of the Asia range if that gives 1:3.
- Stop: beyond the false-break extreme.

### 3.4 Silver Bullet (10:00 to 11:00 New York time)
- Liquidity = high and low of the 3 hours before 10:00.
- Trigger: inside the 10 to 11 window price sweeps that high or low, then moves away leaving an unfilled 5-minute **fair value gap**. Entry = middle of the gap (limit). Stop = beyond the sweep extreme. Target: the opposite liquidity if that gives 1:3.

### 3.5 30-minute range breakout
- Range = 09:30 to 10:00 New York time (weekdays). Window = 10:00 to 13:00.
- Trigger: a 5-minute close beyond the range by at least 5% of its size. Entry = limit at the retest of the broken edge. Stop = beyond the middle of the range.

### 3.6 CRT (candle range theory)
- On the 4-hour (long-term), 1-hour (intraday) and 15-minute (scalp) charts: the latest candle sweeps the previous candle's low (or high) and closes back inside its range.
- Direction: toward the other end of the previous candle. Entry: middle of the sweeping candle (limit), or market if price is already past it. Stop: beyond the sweep. Target: the previous candle's far end if that gives 1:3.

### 3.7 Momentum
- On the 15-minute and 1-hour charts: EMA 9, 21 and 50 stacked in one direction, ADX at least 25, and the 10-candle move at least 1.2x ATR.
- Entry: limit at the EMA21 pullback. Stop: beyond the EMA50 or last swing point.
- Note: "QuantLab momentum" has no published exact rules that I could find. This is a standard momentum rule. Please tell me if you want yours different.

### 3.8 APA (advanced price action)
- On the 15-minute and 1-hour charts: price breaks a swing high (or low) = break of structure, comes back to retest it within 0.3 ATR, and a confirmation candle closes (rejection or engulfing). Stop: beyond the pullback.
- This is my reading of "advanced price action". Please correct it.

### 3.9 SLP (structure, liquidity, point of interest)
- On the 15-minute and 1-hour charts: a candle sweeps an older swing low (or high) and closes back inside = liquidity grab; price then closes beyond the previous opposite swing = structure shift; entry is the unfilled fair value gap left behind (the point of interest). Stop: beyond the sweep.
- This is my reading of SLP. Please correct it.

### 3.10 News
- High-impact USD events are listed in `config/news.json` (you edit it). Within 5 to 60 minutes after the release, if price has moved at least 1.5x the 15-minute ATR, the engine offers a pullback entry (50% of that burst) in the direction of the burst, and only if that direction matches the higher-timeframe bias. It never guesses direction before the release.

## 4. Scoring and confluence
- Score = bias score (aligned with the trade, max 6) + 2 for the setup + 2 for every other strategy pointing the same way within 1.2x the 15-minute ATR of the entry + 1 if reward to risk is 1:4 or better.
- Publish threshold: **8**. Grades: C = 8 and above, B = 9.5 and above, A = 11 and above.
- No duplicate signal for the same symbol, direction and price area within 4 hours, or while one is still open.

## 5. Which market, when
- Gold: only when the market is open (not Friday 21:00 UTC to Sunday 22:00 UTC).
- Bitcoin: any time. Monday to Friday it needs a score 2 points higher (gold has priority); on weekends the normal threshold applies, so Bitcoin gets the weekend.
- Maximum 10 signals per day. There is no minimum: if fewer than 5 setups pass the rules, fewer are shown.
- Scalp = minutes to hours (expires after 3 hours). Intraday = hours (12 hours). Long-term = days (36 hours).

## 6. Honest tracking
- A pending (limit) signal that never reaches its entry is marked expired or cancelled. It is not counted as a win.
- If one candle touches both stop and target, it counts as a loss.
- Results are shown as win rate, average R and total R (R = amount risked), by strategy, symbol and horizon.

## 7. Things I need you to confirm or correct
1. Gold pip = $0.10 (so 300 pips = $30 and 50 pips = $5).
2. The definitions of APA, SLP and Momentum above.
3. The time windows (Asia range, London window, New York times).
4. Whether the 1:3 minimum is right for scalps on gold, where the stop is often only $1 to $3.
5. The minimum bias (2 of 6) and the publish score (8). Lower numbers give more signals and a lower win rate.
