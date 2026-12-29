# Intraday Analysis, 8-Layer Confluence & Smart Exit Playbook (Mode B)

Designed for **deterministic NSE intraday analysis** across user-defined universes (`nifty50` .. `nifty500` or `all_nse` `EQ`-series), replacing loose VWAP/Volume/RSI triggers with a strict **100-point, 8-layer confluence model**, **hard vetoes**, and **precision candle-level entry & exhaustion exits** so users can execute manual `MIS` trades with higher probability and tighter drawdown.

---

## 1. Flexible Multi-User Capacity & Portfolio Hygiene

* **Dynamic Trade Count (`--max-trades`):**
  * Never hardcode a 2-trade limit. Respect whatever count the user specifies (`--max-trades 1`, `3`, `5`, etc.).
  * When unspecified (`--max-trades 0`), display the full **Ranked Leaderboard** of all setups scoring **`>= 80/100`**, grouped into **Tier A+ (`90–100`)** and **Tier A (`80–89`)**.
* **Rank-First Allocation (Never First-Come, First-Served):**
  * Rank all passing setups by **`(Confluence Score, |Relative Strength vs NIFTY 50|, Session Turnover ₹ Cr)`** before issuing calls.
* **Sector Correlation Guard (`--max-per-sector 2`):**
  * By default, cap/flag correlated exposure at **max 2 stocks per NSE sector** so users do not stack identical macro risk—automatically bypassed when `--sector <NAME>` is explicitly requested.
* **Adaptive Risk & MIS Cost-Aware Sizing (`--capital`, `--risk-pct`, `--losses`):**
  * Default risk: `0.5%–1.0%` of capital (`0.75%` CLI default), bounded by `5x` MIS leverage, deducting NSE MIS charges (`min(₹20, 0.03%)` per leg or `--flat-brokerage`, STT `0.025%` sell, exchange `0.00297%`, SEBI `0.0001%`, stamp `0.003%` buy, GST `18%`).
  * Flag high fee drag when charges exceed `25%` of `1R` expected profit.
  * **Consecutive-Loss Guard (`--losses >= 2`):** Automatically raise the entry floor to **`90/100 (Tier A+ Only)`** and advise a **15–20 minute pause** to eliminate revenge trading.
* **"No Trade" Default:**
  * If zero tickers clear all hard vetoes and the score floor (or during blocked session windows), explicitly output **`NO QUALIFYING TRADE — STAY IN CASH`**.

---

## 2. Strict NSE Session Clock (IST)

| IST Window | Phase | Execution Rule |
| :--- | :--- | :--- |
| **`09:15 – 09:30`** | **Observation & Mapping** | **NO ENTRIES ALLOWED.** Record `15m ORB High/Low`, `PDH/PDL`, `Daily CPR Width`, and rank `RS` watchlist. |
| **`09:30 – 11:15`** | **Window 1: Morning Prime** | Primary institutional volume window; breakouts and controlled pullbacks active. |
| **`11:15 – 13:15`** | **Midday Chop Blackout** | **NO FRESH BREAKOUT ENTRIES.** Trail open trades or run strictly gated `Tier A+` pullbacks only (`--allow-midday-pullbacks`). |
| **`13:15 – 14:30`** | **Window 2: Afternoon Momentum** | Secondary entry window (European open / institutional repositioning) for breakouts & continuations. |
| **`14:30 – 15:05`** | **Management Only** | **NO NEW ENTRIES.** Tighten trailing stops on open positions. |
| **`15:05 – 15:10`** | **Hard Square-Off** | Mandatory manual exit of all `MIS` positions before broker auto-square-off charges. |

---

## 3. 100-Point, 8-Layer Confluence Engine (Inverted Cleanly for Shorts)

Every setup must pass all **Hard Vetoes** and score **`>= 80/100`** (`>= 90/100` after consecutive losses):

1. **Layer 1 — Top-Down Macro & Sector Alignment (`15 pts`):**
   * NIFTY 50 (`^NSEI`) aligned vs. intraday VWAP, `20 EMA`, and 5m swing structure (`6 pts`).
   * Corresponding NIFTY Sector Index (`^NSEBANK`, `^CNXIT`, `^CNXPHARMA`, `^CNXMETAL`, `^CNXAUTO`, `^CNXENERGY`, `^CNXFMCG`, `^CNXREALTY`) confirms same bias (`4 pts`).
   * 15-minute Multi-Timeframe (`MTF`) price aligned with 15m `20 EMA` and VWAP (`5 pts`).
2. **Layer 2 — Cross-Sectional Relative Strength (`15 pts`):**
   * Stock session % return vs. NIFTY 50 % return (`8 pts`).
   * **Institutional Absorption (`7 pts`):** During minor NIFTY pullbacks (for longs) or bounces (for shorts), stock holds flat or prints shallower dips / higher lows.
3. **Layer 3 — Market Structure, Key Levels, CPR & Runway (`15 pts`):**
   * Clean break/hold beyond `15m ORB High/Low`, `PDH/PDL`, or `PDC` (`5 pts`).
   * **CPR Width Filter (`4 pts`):** $\text{CPR\%} = \frac{|TC - BC|}{\text{Pivot}} \times 100$. Narrow CPR (`< 0.30%`) earns max trend weight; Wide CPR (`> 0.60%`) carries chop penalty (`-5 pts` on un-retested breakouts).
   * **5m BOS + Minimum `1:2` Runway (`6 pts`):** Break of 5m structure with unobstructed room before `R1/R2/PDH` (or `S1/S2/PDL`).
4. **Layer 4 — Trend Strength, Daily ATR Guard & Squeeze (`15 pts`):**
   * 5m `ADX(14) >= 20` & rising with `+DI / -DI` alignment (`8 pts`). **Hard Veto if `ADX < 18`.**
   * **Daily ATR Exhaustion Guard (`4 pts`):** Compute `(Day High - Day Low) / 14D Daily ATR`. **Hard Veto if `> 65%` consumed before entry.**
   * **BB-Keltner Squeeze Release (`3 pts`):** Bonus when releasing out of `BB(20, 2.0)` inside `KC(20, 1.5×ATR)`.
5. **Layer 5 — Institutional Value & Mean-Reversion Guard (`10 pts`):**
   * Intraday `VWAP ±1σ, ±2σ` bands (`6 pts`): ideal zone between VWAP and `±1σ`. **Hard Veto if stretched beyond `±2.0σ` VWAP.**
   * **Developing POC Proxy (`4 pts`):** Price holding above developing session Point of Control (Long) or below `dPOC` (Short).
6. **Layer 6 — Pullback Execution & Volume Dynamics (`10 pts`):**
   * 5m EMA Ribbon aligned (`9 > 20 > 50` Long; `9 < 20 < 50` Short; `4 pts`).
   * Controlled retest of `9 EMA`, `VWAP`, or breakout level on contracting pullback volume followed by **`RVOL >= 1.5x`** (`6 pts`).
7. **Layer 7 — Momentum & Overheat Check (`10 pts`):**
   * 5m `RSI(14)`: **Hard Veto if `> 75` (Long) or `< 25` (Short).** Peak score in **`45–60` reset-and-curl** zone (Long) / `40–55` (Short).
8. **Layer 8 — Precision Entry Trigger Signal (`10 pts` | Minimum `2 of 4` Required):**
   * **`CLV` Candle Pressure:** $\text{CLV} = \frac{(C - L) - (H - C)}{H - L} \ge +0.50$ with green close (Long) or $\le -0.50$ red close (Short).
   * **Expansion Body + Volume:** Candle body `>= 55%` of range AND `RVOL >= 1.5x`.
   * **Retest & Reclaim / Pattern:** Exact `VWAP` / `9 EMA` / `ORB` retest reclaim or valid directional candlestick pattern.
   * **MACD Histogram + OBV Confirmation:** `MACD(12,26,9)` histogram expanding in trade direction aligned with `OBV`.

---

## 4. Precision Entry & Smart Exit Engine

* **Trigger Entry:** Next candle open / SL-Limit above signal High `+0.05%` (Long) or below signal Low `-0.05%` (Short). Never chase if price already ran `> 0.5R` past trigger.
* **Anti-Sweep Stop-Loss:** Structural swing extreme `± 0.25 × ATR`, automatically nudged past obvious psychological round numbers (e.g. `800`, `1000`).
* **Smart Exit Protocol:**
  1. **Breakeven Lock (`+1.0R`):** Shift SL to entry cost + charges once price hits `+1.0R`.
  2. **Target 1 (`+1.5R`):** Book 50% size (or trim at `PDH/R1/+2σ VWAP`).
  3. **Dynamic Runner Trail (`+2.5R`):** Trail remaining position below 5m `9 EMA` or `Supertrend(10, 2.5)`.
  4. **Early Exhaustion Exit:** Exit immediately on a 5m close back through `VWAP + 9 EMA` on rising volume, extreme opposite `CLV` bar at `±2σ VWAP` / `> 80% Daily ATR`, or two consecutive contracting MACD histogram bars above `RSI 78` (`< 22` Short).
  5. **Hard Time Exit:** Square off all MIS positions between **`15:05–15:10 IST`**.
