# Classical Technical Analysis & Smart Money Concepts (SMC) Playbook

Unified technical & institutional execution rulebook for Indian equities (NSE), combining **Classical Technical Analysis** (*Ashwani Gujral & Prasanna Khemariya*), **Smart Money Concepts (SMC)**, and **Universal Money Management** — paired with the **Free No-Broker Live NSE Hybrid** (`yfinance` multi-timeframe structure + `nseindia.com` live LTP quote verification).

---

## Part I: Classical Technical Analysis & Execution

### 1. Top-Down Multi-Timeframe Workflow ("In Gear")
1. **Market Trend:** Check **Nifty 50 (`^NSEI`)** vs. **`50 DMA`** (above = bullish bias; below = bearish/defensive).
2. **Sector Strength:** Buy leaders in strong sectors during uptrends; avoid sideways/lagging stocks.
3. **Timeframe Alignment:**
   * **Weekly (`1W`):** Primary trend & major structural support/resistance (`50 EMA` / `20 EMA`).
   * **Daily (`1D`):** Chart patterns, `Railway-Line` (`20/50/8 DMA`), breakouts/breakdowns.
   * **Intraday (`15m` / `5m`):** Fine-tune exact entry trigger, confirm live NSE LTP, and minimize stop-loss.
   * *Rule:* Never take a Daily/15m long against a bearish Weekly trend unless trading an explicit reversal at Weekly HTF demand.

### 2. Market Regime Filter: 14-Period ADX & +DI / -DI
Always check `ADX(14)` before trusting trend or oscillator signals:
* **`ADX < 20` (Sideways / Chop):** Trend indicators (`EMA/MACD`) whipsaw. Trade **Oscillators (`RSI 30/70`, `Stochastic 20/80`)** at range extremes and cut position size to **`60%`**. (`ADX < 18` = tight base before major breakout).
* **`ADX` crossing `20–25`:** Trend birth — switch to **Trend-Following (`EMA`, `MACD`, `Railway-Line`)**. Long when `+DI > -DI`; short when `-DI > +DI`.
* **`ADX > 30`:** Strong trend — trade **only with the trend** on pullbacks.
* **`ADX > 40` (and turning down):** Overextended — tighten trailing stops or book partial profits toward `20 EMA`.

### 3. Trendlines, Candlesticks & Chart Patterns
* **Trendlines:** 2 pivots draw, **3rd touch validates**. Place stops **`1%–3%` below** uptrend line. Warning sign: returning to an uptrend line on heavy volume.
* **Key Reversal Signals at S/R:**
  * *Bullish:* `Hammer`, `Bullish Engulfing`, `Morning Star`, `Bullish Harami`, **`Spring`** (false downside breakdown snapping back inside).
  * *Bearish:* `Shooting Star`, `Hanging Man`, `Bearish Engulfing`, `Evening Star`, `Dark Cloud Cover`, **`Upthrust`** (false upside breakout failing back inside).
  * *Doji:* Profit-booking warning after an extended run; wait for next candle confirmation.
* **Chart Patterns:**
  * *Reversals:* `Head & Shoulders`, `Inverted H&S`, `Double Top (M)` / `Double Bottom (W)` (2nd bottom within 3–4% of 1st), Stage 1–2 bases (avoid Stage 3–4 distribution), `Broadening Formation` (stay out).
  * *Continuations:* `Flags & Pennants` (sloping against trend, expanding volume on breakout), `Falling Wedge` (bullish) / `Rising Wedge` (bearish), `Triangles` (cancel pending orders if price reaches the last 1/3 apex).

### 4. Volume, OBV & Open Interest (OI) Confirmation
* **Price Up + Vol Up:** Healthy trend; respect breakouts.
* **Price Up + Vol Down:** Weak demand — reversal warning.
* **Price Down + Vol Down:** Healthy pullback in strong hands.
* **Price Down + Vol Up:** Distribution (unless massive climax volume after prolonged decline).
* **OBV Divergence:** Price higher high + OBV flat/lower = bearish warning; Price lower low + OBV higher low = accumulation.

### 5. Railway-Line Theory (Positional Swing Strategy)
1. Plot **`20 DMA`** and **`50 DMA`** on the Daily chart.
2. Wait after crossover until a clear gap opens and both `20 DMA` & `50 DMA` slope **parallel in the same direction**.
3. **Entry Trigger:** Pullback finds support at `20 DMA` or `50 DMA`, followed by a strong green breakout candle above recent days' highs.
4. **Initial Stop-Loss:** Below the pullback swing low.
5. **Exit & Trailing:** Book **50% profit** at prior swing high; trail remaining **50%** with **`8 DMA`** (exit on close below `8 DMA`).

### 6. Trailing Stops by Horizon
* **2–3 Days:** `9 EMA` / `10 EMA`
* **2–3 Weeks:** `20 EMA`
* **2–3 Months:** `50 EMA`
* **1+ Year:** `200 EMA`

---

## Part II: Smart Money Concepts (SMC)

### 1. Timeframe Hierarchy & Liquidity
* **Daily (`D1`):** Directional bias, `PDH / PDL` (Previous Day High/Low) sweeps.
* **15-Minute (`M15`):** Map structure, **Inducement (`IDM`)**, **Fair Value Gaps (`FVG`)**, and **Order Blocks (`OB`)**.
* **1-Minute (`M1`) / Live Trigger:** Wait for `M15` POI tap or `IDM` sweep before executing on live NSE LTP.

### 2. Strict Market Structure Rules
* **Valid Pullback:** A candle must **sweep liquidity** below the prior bullish impulse candle's low (in an uptrend) or above the prior bearish candle's high (in a downtrend). Inside bars are **not** valid pullbacks.
* **Inducement (`IDM`):** Extreme of the **last valid pullback** before a Break of Structure (`BOS`).
  * **Golden Rule:** **No `IDM` sweep = No Trade** (otherwise you are the liquidity).
* **`BOS` vs. `CHoCH` (Body Close Mandatory):**
  * **`BOS` (Continuation):** Candle **body closes** beyond prior `HH` (bullish) or `LL` (bearish).
  * **`CHoCH` (Reversal):** Candle **body closes** below last confirmed `HL` (bullish-to-bearish) or above last `LH` (bearish-to-bullish).
  * **Wick-Only Poke:** A wick past `BOS`/`CHoCH` that closes back inside is a **Liquidity Sweep (`Sweeped BOS/CHoCH`)**, not a structural break.

### 3. Imbalance (`FVG`), Order Blocks (`OB`) & 6 Entry Setups
* **Imbalance (`FVG`):** 3-candle gap where Candle 1 and Candle 3 wicks do not overlap. Use as confluence to validate an `OB`.
* **Valid Order Block (`OB`):** Last opposing candle before an impulse that satisfies **all 3**: (1) Liquidity Grab, (2) Adjacent unmitigated `FVG`, and (3) Causes a `BOS`.
* **IFC (Institutional Funding Candle):** Pin-bar / Hammer / Shooting Star that sweeps `IDM`, `OB`, or `PDH/PDL` and closes back inside.
* **6 Sequential SMC Setups:** (1) `IDM` sweep with `IFC`, (2) First `OB` past `IDM` (`OB-IDM`), (3) `IFC` sweep of `OB-IDM`, (4) Sweep of intermediate liquidity zone, (5) Extreme liquidity sweep before `CHoCH`, (6) Extreme `OB` at `CHoCH` boundary (`OB-EXT`).
* **SMC Stop & Target:** Stop strictly beyond refined `OB` / `IFC` wick / `CHoCH`; target opposing `BOS` / unmitigated `POI` / `PDH-PDL` aiming for **`1:3` to `1:5+` RR**.

---

## Part III: Universal Money Management & Risk Rules

* **2% Risk Rule:** Never risk more than **`2%` of total capital** per trade (`1%` for futures).
* **Position Size Formula:**
  $$\text{Quantity} = \left\lfloor \frac{\text{Capital} \times \text{Risk\%}}{|\text{Entry Price} - \text{Stop Loss}|} \right\rfloor$$
* **6% Monthly Cap:** If account equity drops **`6%`** below prior month's close, halt trading for the month.
* **Minimum Risk-to-Reward:** **`1:3`** for classical setups; **`1:5+`** for refined SMC setups.
* **Never Average Down:** Only pyramid winners (`+50%` increment after `+1R` move + consolidation breakout).
* **Protection & Time Stops:** Use mechanical stops only; move to breakeven after `+1R`; protect `50%` of open profits once well in the money; apply a **`5-day` swing time stop** if price stalls without progress.

---

## Part IV: Unified Technical + SMC Gate (Format 1 & Format 2)

Every stock evaluated by `scripts/tech_smc_scan.py` is scored out of **10 Technical/SMC points** alongside the **20-Point Fundamental Scorecard** (`Total /30`):
* **Multi-Timeframe Trend Alignment (`0–2.5 pts`):** Above `50 W-EMA` + `20/50/200 DMA` + `Railway-Line` parallel slope.
* **ADX Regime & Directional Alignment (`0–2.0 pts`):** `ADX > 20` with `+DI > -DI` (or valid `ADX < 20` oversold range bounce).
* **Momentum & Volume/OBV (`0–2.0 pts`):** `MACD` bullish, `RSI` in sweet spot (`40–68` in uptrend), rising `OBV` / healthy volume.
* **SMC Structure & Liquidity (`0–2.5 pts`):** Bullish `BOS` intact (no bearish `CHoCH`), `IDM` swept or resting at unmitigated `OB/FVG` demand, clean `1:3+` RR to opposing liquidity.
* **Candlestick Trigger (`0–1.0 pt`):** Bullish Daily/Weekly reversal or breakout candle (`Hammer`, `Engulfing`, `Morning Star`, `Marubozu`).
