# Strategy Backtester & Monte Carlo Validation Playbook (Mode D)

Designed so any user can describe an indicator or price-action strategy in plain English, test it on historical NSE data (`1d`, `1wk`, `15m`, `5m`) with **zero look-ahead bias**, stress-test it via **Monte Carlo simulation**, and receive a **simple-English verdict** showing whether the probability of profit beats the probability of loss (`P(Profit) > P(Loss)`).

---

## 1. Zero Look-Ahead & Execution Rules
- **Next-Bar Execution:** Signals computed on completed bar `t` (`Close[t]`) **always execute at `Open[t+1]`** (never at `Close[t]` using future `High[t]/Low[t]`).
- **Conservative Intrabar Tie-Breaker:** If a single candle touches both Stop-Loss and Target, the engine assumes **Stop-Loss was hit first** so backtest returns are never artificially inflated.
- **No `eval` / `exec`:** User strategies are translated into a declarative JSON rule spec (`entry_rules`, `exit_rules`, `stop_loss`, `target`, `side`, `timeframe`) and evaluated safely.

---

## 2. Realistic NSE Costs & Slippage
Every trade deducts round-trip costs before computing Net P&L and Monte Carlo distributions:
- **Delivery / Swing (`1d` / `1wk`):** `0.15%` round-trip default (covers STT `0.1%` buy+sell, NSE exchange/SEBI charges, stamp duty, GST, and realistic slippage).
- **Intraday MIS (`5m` / `15m`):** `0.06%` round-trip default (covers `0.025%` sell-side STT, discount brokerage, exchange/SEBI charges, GST, and intraday slippage).
- Overrideable via `--cost-pct` when the user specifies custom brokerage/slippage.

---

## 3. Supported Indicators & Presets
### A. Dynamic Rule Indicators (User-Specified)
Users can combine any of these in `entry_rules` / `exit_rules`:
- **Price & Moving Averages:** `Close`, `Open`, `High`, `Low`, `Volume`, `SMA_<n>`, `EMA_<n>` (e.g., `EMA_20`, `SMA_200`, `EMA_8`)
- **Momentum & Oscillators:** `RSI_<n>` (default `14`), `MACD`, `MACD_SIGNAL`, `MACD_HIST`, `STOCH_K`, `STOCH_D`
- **Trend & Volatility:** `ADX_<n>`, `PLUS_DI`, `MINUS_DI`, `ATR_<n>`, `BB_UPPER_<n>`, `BB_LOWER_<n>`, `BB_MID_<n>`, `SUPERTREND_<p>_<m>`
- **Volume & Intraday:** `OBV`, `VOL_SMA_<n>`, `RVOL`, `VWAP`
- **Operators:** `>`, `>=`, `<`, `<=`, `==`, `crosses_above`, `crosses_below` (comparing indicator-to-number or indicator-to-indicator).

### B. Built-In Skill Presets (`--preset`)
- `railway_line`: `EMA_20 > EMA_50` (rising parallel), `Close > EMA_200`, `ADX_14 > 20`, pullback/bounce trigger, `8 DMA` trail or `1:3` R:R.
- `rsi_trend_dip`: `Close > SMA_200` and `RSI_14 < 35` (or crosses back above `35`), `3%` SL / `9%` TP (`1:3`).
- `ema_crossover`: `EMA_9` crosses above `EMA_21` with `ADX_14 > 20`.
- `orb_vwap`: Intraday `Close > VWAP` & `RVOL >= 1.5` breakout above morning `15m ORB High` (for `5m`/`15m`).

---

## 4. Monte Carlo Simulation & Majority-Profitable Cases (`P(Profit) > P(Loss)`)
After collecting historical trades (`R-multiples` and `%` returns):
1. **1,000+ Randomized Iterations:** Resamples/shuffles the trade sequence (`bootstrap` with/without replacement) and injects slight slippage noise (`±0.02%`) to simulate realistic future paths.
2. **Core Probabilities:**
   - **Probability of Profit (`P(Profit)`):** `%` of Monte Carlo simulations ending with `Net Return > 0%`.
   - **Probability of Loss (`P(Loss)`):** `%` of simulations ending `<= 0%`.
   - **95% Worst-Case Max Drawdown:** The 95th percentile drawdown across all 1,000 runs.
   - **Risk of Ruin (`>= 20%` DD):** `%` of runs hitting a `20%+` account drawdown.
3. **Out-of-Sample (Walk-Forward) Check:** Splits history into **70% In-Sample (Older)** and **30% Out-of-Sample (Recent)** to verify the edge still works in recent market conditions.
4. **Regime & Majority-Profitable Case Breakdown:** Breaks down trades by market regime (**Bullish `Close > SMA_200`**, **Bearish `Close < SMA_200`**, **Trending `ADX > 20`**, **Sideways `ADX <= 20`**) so the user sees **exactly which market cases give `P(Profit) > P(Loss)`** and where to stay out.

---

## 5. Plain-English Verdict Rules
- **`PASS — EDGE CONFIRMED (P(Profit) > P(Loss))`:** `Trades >= 20`, `Expectancy > 0`, `Profit Factor > 1.2`, and `Monte Carlo P(Profit) >= 60%` (majority profitable).
- **`MARGINAL / CONDITIONAL EDGE`:** `P(Profit) > 50%` and `Expectancy > 0`, but `< 20` trades, `Profit Factor 1.0–1.2`, or weak recent Out-of-Sample performance.
- **`FAIL — AVOID / NEGATIVE EDGE`:** `P(Profit) <= 50%`, `Expectancy <= 0`, or `Profit Factor <= 1.0`.
- **Data Caveat:** Always state the exact tested date range (`yfinance` daily/weekly spans years; `5m`/`15m` intraday is capped at **60 days**).
