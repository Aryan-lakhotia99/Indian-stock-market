# 8-Layer NSE Intraday Leaderboard (nifty500)

- Session Clock: `10:00 IST` | Phase: `WINDOW_1_MORNING_PRIME` (Breakouts & pullbacks active)
- NIFTY 50 Regime: `BULLISH` (`+0.34%` vs prev close, holding above VWAP & 20 EMA)
- Liquid stocks evaluated: `185 / 500` | Min Score: `80/100` (`Tier A+ >= 90`, `Tier A 80–89`) | Sector Correlation Cap: `2 per sector`

| Rank | Ticker | Sector | Tier | Score | Bias | LTP | Entry | Stop_Loss | Target_1 | Target_2 | Qty | Est_Fees | RS_Nifty | RVOL | Precision |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| 1 | GRAPHITE.NS | Capital Goods | Tier A+ | 91.5 | LONG | 841.25 | 842.00 | 830.38 | 859.43 | 871.05 | 64 | 62.10 | +3.85 | 2.66 | CLV(+0.82)+Expand(72%+2.7x)+VWAP/EMA9_Retest+MACD_Hist+OBV |
| 2 | SUNPHARMA.NS | Healthcare | Tier A | 86.0 | LONG | 2110.00 | 2112.10 | 2094.50 | 2138.50 | 2156.10 | 42 | 103.85 | +1.29 | 3.33 | CLV(+0.74)+Expand(68%+3.3x)+MACD_Hist+OBV |
| 3 | URBANCO.NS | Consumer Services | Tier A | 84.5 | LONG | 197.10 | 197.45 | 194.20 | 202.33 | 205.58 | 230 | 53.20 | +2.85 | 3.46 | CLV(+0.65)+VWAP/EMA9_Retest+MACD_Hist+OBV |
| 4 | BSE.NS | Financial Services | Tier A | 82.0 | LONG | 4187.00 | 4190.00 | 4148.50 | 4252.25 | 4293.75 | 18 | 92.40 | +6.16 | 6.07 | CLV(+0.79)+Expand(71%+6.1x)+MACD_Hist+OBV |

## Smart Exit Protocol Applied to All Qualifying Trades
- **Breakeven Lock (`+1.0R`):** Trail Stop-Loss to entry cost + charges buffer immediately upon reaching `+1.0R`.
- **Target 1 (`+1.5R`):** Book `50%` quantity and trail remaining `50%` below `5m 9-EMA` / `Supertrend(10, 2.5)`.
- **Early Exhaustion Exit:** Exit manually on a `5m` candle closing firmly through `VWAP + 9-EMA` with rising volume, or `2` consecutive shrinking `MACD` histogram bars at `±2σ VWAP` / `RSI > 78`.
- **Hard Square-Off:** Close all open `MIS` positions between **`15:05–15:10 IST`**.
