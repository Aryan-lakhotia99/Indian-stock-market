# Indian Stock Market

![Indian Stock Market Skill Banner](./assets/banner.png)

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-blue?style=flat-square" alt="Python 3.10+" />
  <img src="https://github.com/Aryan-lakhotia99/indian-stock-market/actions/workflows/tests.yml/badge.svg" alt="Tests" />
  <img src="https://img.shields.io/badge/License-MIT-green.svg?style=flat-square" alt="MIT License" />
  <img src="https://img.shields.io/badge/API%20Keys-Zero%20Required-brightgreen?style=flat-square" alt="Zero API Keys" />
  <img src="https://img.shields.io/badge/Coverage-NSE%20%7C%20BSE%20%7C%20AMFI-orange?style=flat-square" alt="NSE BSE AMFI" />
  <img src="https://img.shields.io/badge/Backtester-Zero%20Look--Ahead-purple?style=flat-square" alt="Zero Look-Ahead Backtester" />
  <img src="https://img.shields.io/badge/Monte%20Carlo-1000%2B%20Runs-teal?style=flat-square" alt="Monte Carlo 1000+ Runs" />
</p>

**Unified AI Agent Skill for Indian Stock Market (NSE/BSE) Fundamental Analysis (20-Pt Scorecard), Classical Technical + Smart Money Concepts (10-Pt SMC Scorecard), Broad-NSE Intraday Scanner, Indian Mutual Fund Overlap Analyzer, and Strategy Backtester + Monte Carlo Validator.**

Built for **Antigravity**, **Claude Code**, **Cursor**, and **Gemini CLI**, this repository packages **all stock & mutual fund workflows into one single skill** ([SKILL.md](./SKILL.md) + Python `scripts/` + `references/`) — defaulting to **all 500 Nifty 500 stocks** (`all_nse` also supported) with a **Free No-Broker Live NSE Hybrid** (`nseindia.com` live LTP + `yfinance` `1W` / `1D` / `30m` / `15m` candles) and **zero paid API keys**.

---

## Table of Contents

- [How It Works (Architecture)](#how-it-works-architecture)
- [Unified 30-Point Evaluation System (Fundamental + Technical & SMC)](#unified-30-point-evaluation-system-fundamental--technical--smc)
- [Beginner 2-Minute Setup (Copy-Paste Prompts)](#beginner-2-minute-setup-copy-paste-prompts)
- [Mode B: Broad-NSE Intraday Scanner & Trade Helper](#mode-b-broad-nse-intraday-scanner--trade-helper)
- [Mode C: Mutual Fund Analyzer, Rolling Alpha & Overlap](#mode-c-mutual-fund-analyzer-rolling-alpha--overlap)
- [Mode D: Strategy Backtester & Monte Carlo Validator](#mode-d-strategy-backtester--monte-carlo-validator)
- [Direct CLI Reference & `--out` Export](#direct-cli-reference----out-export)
- [Repository Structure](#repository-structure)
- [FAQ (Frequently Asked Questions)](#faq-frequently-asked-questions)
- [Running Tests & Disclaimers](#running-tests--disclaimers)
- [Tags](#tags)

---

## How It Works (Architecture)

```mermaid
flowchart TD
    U["User Prompt (Discovery / Single Stock / Intraday / Mutual Fund)"] --> R["SKILL.md Single-Skill Router"]
    R -->|"Fundamental-Only (Nifty 500 / Stock)"| F["scripts/fundamental_scan.py (20-Pt Scorecard)"]
    R -->|"Technical-Only (Nifty 500 / Stock)"| T["scripts/tech_smc_scan.py --tech-only (10-Pt Tech+SMC)"]
    R -->|"Unified Both (Format 1 & Format 2)"| U2["scripts/tech_smc_scan.py (30-Pt Unified + Live NSE Hybrid)"]
    R -->|"Intraday 5m/15m"| B["scripts/intraday_scan.py (VWAP + 15m ORB + RVOL)"]
    R -->|"Mutual Fund / Overlap"| C["scripts/mf_analyzer.py (AMFI Rolling CAGR/Alpha + Overlap %)"]
    R -->|"Backtest & Monte Carlo"| D["scripts/backtest_engine.py (Custom Rules + 1,000-Run MC)"]

    F & U2 --> O1["Score /20 or /30, PEG, Fair Price, MoS%, Verified Bank Targets"]
    T & U2 --> O2["ADX, Railway-Line, BOS/CHoCH/IDM/OB/FVG, Entry, SL, 1:3 RR, 8-DMA Trail, 2% Risk Qty"]
    B --> O3["GO/AVOID, Trigger Entry, SL, 1:2 & 1:3 Targets, 1% Risk Qty"]
    C --> O4["Direct TER, Rolling Beat %, Overlap Verdict, Core-Satellite SIP/STP"]
    D --> O5["Win Rate, PF, NSE Net Return, P(Profit) vs P(Loss), 95% Worst DD, Best Regimes"]
```

---

## Unified 30-Point Evaluation System (Fundamental + Technical & SMC)

Stocks can be scanned across **all 500 Nifty 500 constituents** (or `all_nse` `EQ`-series) in **three ways**: **Fundamental-Only (`/20`)**, **Technical + SMC Only (`/10`)**, or **Both Combined (`/30`)**.

### 1. Fundamental Scorecard (`20 Points Total`)
Full rubric: [references/fundamental-scorecard.md](./references/fundamental-scorecard.md)

* **Stage 1 — Gatekeeper (`10 Points` | Pass Threshold: `>= 6.5/10`, or `>= 5.5/10` for Banks/NBFCs):**

| Parameter | Points | Evaluation Criteria |
| :--- | :---: | :--- |
| **Sales Growth (5Y CAGR & 1Y)** | `1.0` | `> 10%` 5Y CAGR & accelerating YoY revenue |
| **Profit Growth (5Y CAGR & 1Y)** | `1.0` | `> 15%` 5Y CAGR & consistent bottom-line growth |
| **Operating Profit Margin (OPM %)** | `1.0` | Above sector floor (`22%` IT, `25%` Pharma, `18%` FMCG, `8–10%` Mfg/Auto) |
| **Return on Equity (ROE %)** | `1.0` | `> 15%` consistent multi-year ROE |
| **Return on Capital Employed (ROCE %)** | `1.0` | `> 15%` consistent multi-year ROCE *(ex-BFSI)* |
| **Debt-to-Equity (`D/E`)** | `1.0` | `< 0.5` (`0` preferred; `<= 1.0` tolerable for cap-heavy sectors) |
| **Current Ratio (`CR`)** | `1.0` | `>= 1.5` short-term liquidity cushion |
| **Interest Coverage (`IC`)** | `1.0` | `>= 3.0x` EBIT / Interest Expense |
| **Relative Valuation (`Stock P/E` vs `Ind P/E`)** | `1.0` | Trades at discount or fair multiple vs. Industry P/E |
| **Return on Assets (`ROA %`)** | `1.0` | Above sector minimum (`20%` IT, `15%` FMCG, `8%` Mfg/Pharma, `>= 0.8%` BFSI) |

* **Stage 2 — Deep Quality (`10 Points`):**

| Parameter | Points | Evaluation Criteria |
| :--- | :---: | :--- |
| **Quarterly Trend (2Y / 8 Quarters)** | `2.0` | YoY/QoQ revenue expansion & stable/improving OPM |
| **Annual P&L Consistency** | `3.0` | Multi-year revenue, operating profit, and PAT compounding |
| **Balance Sheet Health** | `1.0` | Growing reserves vs. contained/declining borrowings |
| **Operating Cash Flow (`OCF`)** | `1.0` | Positive `OCF` scaling with Net Profit (`OCF/PAT >= 70%`) |
| **Working Capital & Capital Efficiency** | `2.0` | `Debtor Days <= 120` & stable/rising `ROCE` |
| **Shareholding & Governance** | `1.0` | `Promoter > 40%`, `Public < 50%`, `0%` (or minimal) pledge, FII/DII/MF trend |

* **Valuation & Moat Metrics Evaluated:**
  * `Fair Price = Current EPS × Industry P/E` *(flags `Stock P/E > 2 × Industry P/E`)*
  * `Margin of Safety (MoS %) = (Fair Price - CMP) / Fair Price × 100` *(`>= 20%` target for value lumpsum)*
  * `PEG Ratio = Stock P/E ÷ 5Y Profit CAGR` *(`< 1.0` preferred)*
  * `3-Year Target = Current EPS × (1 + 2/3 × 5Y Profit Growth)^3 × Industry P/E`
  * **Institutional Brokerage Targets:** Yahoo Finance consensus + live verified reports (**JP Morgan, Morgan Stanley, Goldman Sachs, Jefferies, Citi, Nomura, CLSA, Motilal Oswal, Kotak**) — **shown only when verified in live search**.

---

### 2. Technical & Smart Money Concepts (SMC) Scorecard (`10 Points Total`)
Full rubric: [references/technical-smc-playbook.md](./references/technical-smc-playbook.md)

| Parameter | Points | Evaluation Criteria |
| :--- | :---: | :--- |
| **Multi-Timeframe Trend & Railway-Line** | `2.5` | Weekly close `> 50 W-EMA` (`0.75`); Daily close `> 50 & 200 DMA` (`1.0`); `20 DMA > 50 DMA` parallel rising (`0.75`) |
| **ADX(14) & `+DI / -DI` Regime** | `2.0` | `ADX 20–40` with `+DI > -DI` (`2.0`); `ADX > 40` overextended (`1.25`); `ADX < 20` sideways (`0.5–0.75`, size `60%`) |
| **Momentum & Volume / OBV** | `2.0` | `MACD` histogram positive/rising (`0.75`); `Daily RSI` in `40–68` (`0.75`); rising `OBV` (`0.5`) |
| **SMC Structure & Liquidity** | `2.5` | Bullish `BOS` intact / no bearish `CHoCH` (`1.25`); `IDM` or `PDH/PDL` liquidity swept (`0.75`); unmitigated `OB` / `FVG` (`0.5`) |
| **Candlestick Confirmation** | `1.0` | Bullish Daily trigger (`Hammer`, `Bullish Engulfing`, `Morning Star`, `Bullish Marubozu`, `Spring`) |

* **Timeframes Used (Free No-Broker Hybrid):** `1W` (Primary Trend) → `1D` (Structure/Railway-Line) → **`30m` & `15m`** (Intraday/Swing `IDM` & `OB` timing) + `nseindia.com` live LTP verification (with `yfinance` fallback).
* **Money Management & Exit Thresholds:** `2%` max risk per trade (`Quantity = (Capital × 2%) ÷ |Entry - SL|`), `6%` monthly drawdown cap, minimum **`1:3` Risk-to-Reward** (`Target 1 = 1:3`, `Target 2 = 1:4.5`), mechanical Stop-Loss below `Demand OB` / swing low, **`8 DMA`** trailing exit, and **`5-day`** swing time stop.

---

### 3. Unified Rating & Verdict Rules (`Total /30`)

| Condition | Verdict |
| :--- | :--- |
| `Stage 1 Fundamental FAIL (< 6.5/10)` | **`STOP / AVOID`** *(Weak business/balance sheet)* |
| `Stage 1 PASS` + `Tech >= 6.5/10` + `MoS >= 0%` + `BOS/DI aligned` + `RSI <= 72` | **`BUY`** *(Fundamental + Tech/SMC aligned)* |
| `Stage 1 PASS` + `Tech >= 6.5/10` + `MoS < 0%` | **`WAIT / OVERVALUED`** *(Good chart, negative Margin of Safety)* |
| `Stage 1 PASS` + `Tech 4.75–6.25/10` | **`WAIT FOR TRIGGER`** *(Wait for `IDM` sweep / `20 DMA` pullback)* |
| `Tech < 4.75/10` or `Bearish CHoCH` or `-DI > +DI` | **`AVOID / EXIT`** *(Weak Technical/SMC structure)* |

---

## Beginner 2-Minute Setup (Copy-Paste Prompts)

### Step 1: Install in 1 Command
```bash
npx skills add Aryan-lakhotia99/indian-stock-market
```
Or clone manually and install Python dependencies (`yfinance`, `pandas`, `numpy`, `requests`):
```bash
git clone https://github.com/Aryan-lakhotia99/indian-stock-market.git
cd indian-stock-market
pip install -r requirements.txt
```
Copy this folder to your agent's skill directory:
- **Antigravity (Workspace / Global):** `.agents/skills/indian-stock-market/` or `~/.gemini/config/skills/indian-stock-market/`
- **Claude Code / Cursor / Gemini CLI:** `.claude/skills/indian-stock-market/` (or `.cursor/rules/` / project skills folder)

> **Using ChatGPT or Claude Web without terminal tools?** Paste [SKILL.md](./SKILL.md) + [references/fundamental-scorecard.md](./references/fundamental-scorecard.md) + [references/technical-smc-playbook.md](./references/technical-smc-playbook.md) into Custom Instructions or a Project.

### Step 2: Copy-Paste Prompt Cheat Sheet

| What You Want | Copy & Paste This Prompt |
| :--- | :--- |
| **Unified Discovery (Format 1 — Both)** | *"Scan Nifty 500 and find the best stocks combining Fundamental + Technical/SMC analysis with `PEG < 1`, Margin of Safety, Entry, Stop-Loss, and Targets."* |
| **Single-Stock Unified Audit (Format 2)** | *"Analyze `ACE` (or `TCS` / `LUPIN`). Give me the Fundamental + Technical/SMC score out of 30, whether to buy or stop, Entry, Stop-Loss, and Exit levels."* |
| **Technical-Only Scan (Nifty 500)** | *"Recommend the best Nifty 500 stocks from technical analysis and SMC only (`30m`/`1D`/`1W`) with Entry, SL, and `1:3` Targets."* |
| **Fundamental-Only Audit** | *"Give me a fundamental-only audit of `NEULANDLAB` with 20-point score, `PEG`, Margin of Safety, and big-bank brokerage targets."* |
| **Scan All Intraday Setups (Mode B)** | *"Scan all NSE stocks on `5m`/`15m` right now and show every qualifying intraday setup with Entry, Stop-Loss, Targets, and share quantity for ₹1,00,000 capital."* |
| **Compare Mutual Funds & Overlap (Mode C)** | *"Compare Parag Parikh Flexi Cap vs HDFC Flexi Cap Direct Growth. Check Direct expense ratio, 3Y rolling returns, portfolio overlap %, and SIP/STP timing."* |
| **Backtest & Monte Carlo (Mode D)** | *"Backtest buying when `EMA 9` crosses above `EMA 21` and `ADX > 20` on `RELIANCE` for 3 years with `2%` SL and `1:3` target. Run Monte Carlo and tell me the probability of profit in simple English."* |

---

## Mode B: Broad-NSE Intraday Scanner & Trade Helper

Full rubric: [references/intraday-playbook.md](./references/intraday-playbook.md)

- **Broad Universe:** Defaults to **`nifty500`** (`500` Large/Mid/Small Cap NSE stocks) with **`--universe all_nse`** scanning **`2,200+` `EQ`-series NSE stocks** (excluding `BE`/`BZ` trade-to-trade stocks). Uses `--top 0` by default to show **all** qualifying intraday setups.
- **Tradability Guardrails:** Filters out `LTP < ₹50` and `session turnover < ₹2.0 Cr`.
- **4-Confluence Strategy:** Anchored Intraday `VWAP`, `15m ORB` + `PDH/PDL` + `20-EMA`, `RVOL >= 1.2x`, and Candlestick patterns (`1%` risk sizing, `1:2` & `1:3` R:R).

---

## Mode C: Mutual Fund Analyzer, Rolling Alpha & Overlap

Full rubric: [references/mutual-fund-playbook.md](./references/mutual-fund-playbook.md)

- **NAV & Benchmark Engine (`mfapi.in` + `yfinance`):** `1Y/3Y/5Y/10Y` CAGR, **1Y & 3Y Rolling Returns** (Mean, Min, Max, Beat %), **Alpha, Beta, Sharpe, Sortino, Downside Capture, Max Drawdown** (Direct Plan – Growth).
- **20-Point MF Scorecard:** Rolling Consistency (`6 pts`), Risk-Adjusted Alpha (`6 pts`), Direct TER / Tenure / Turnover / AUM (`4 pts`), Overlap & Valuation (`4 pts`).
- **Portfolio Overlap Math:** $\sum_{i \in X \cap Y} \min(w_{X,i}, w_{Y,i})$ (`< 20%` High Diversification, `20–35%` Moderate, `> 40%` Redundant).

---

## Mode D: Strategy Backtester & Monte Carlo Validator

Full rubric: [references/backtest-playbook.md](./references/backtest-playbook.md)

- **Plain-English Strategy $\rightarrow$ JSON Rule Engine:** Users can describe any indicator or price-action rule (`RSI`, `SMA`/`EMA`, `ADX`, `ATR`, `MACD`, `Bollinger Bands`, `Stochastic`, `SuperTrend`, `OBV`, `VWAP`, `RVOL`) or run built-in presets (`railway_line`, `rsi_trend_dip`, `ema_crossover`, `orb_vwap`).
- **Zero Look-Ahead & Realistic NSE Costs:** Signals evaluated on completed bar `t` execute at `Open[t+1]` with conservative Stop-Loss-first intrabar tie-breaking, deducting `0.15%` round-trip costs for delivery (`1d`/`1wk`) or `0.06%` for intraday (`5m`/`15m`).
- **Monte Carlo Simulation (`1,000+` Runs):** Bootstraps trade `R`-multiples with slippage jitter to report **Probability of Profit (`P(Profit)`) vs. Probability of Loss (`P(Loss)`)**, Median Return, `P10..P90` range, `95%` Worst-Case Drawdown, and Risk of Ruin (`>= 20%` DD).
- **Walk-Forward & Regime Cases:** Compares **Older 70% vs. Recent 30%** Out-of-Sample performance and breaks down **Bull (`> 200SMA`)**, **Bear (`< 200SMA`)**, **Trending (`ADX > 20`)**, and **Sideways (`ADX <= 20`)** cases to highlight where `P(Profit) > P(Loss)`.

---

## Direct CLI Reference & `--out` Export

All scripts support `--json` and `--out <file.md | file.csv>`.

### Unified Fundamental + Technical/SMC Scanner (`scripts/tech_smc_scan.py`)
```bash
# Format 1: Autonomous Nifty 500 Unified Discovery (Fundamental + Technical/SMC)
python scripts/tech_smc_scan.py --universe nifty500 --top 8 --capital 100000 --risk-pct 2.0

# Format 1 with strict PEG < 1 & Margin of Safety >= 15% filter
python scripts/tech_smc_scan.py --universe nifty500 --max-peg 1.0 --min-mos 15 --top 8 --out reports/unified_picks.md

# Format 1 Technical + SMC Only across all 500 Nifty 500 stocks
python scripts/tech_smc_scan.py --tech-only --universe nifty500 --top 8 --capital 100000 --risk-pct 2.0

# Format 2: Single-Stock Unified Audit (or add --tech-only)
python scripts/tech_smc_scan.py --ticker ACE --capital 100000 --risk-pct 2.0
```

### Fundamental-Only Scanner (`scripts/fundamental_scan.py`)
```bash
# Autonomous Nifty 500 discovery & export Markdown
python scripts/fundamental_scan.py --universe nifty500 --top 12 --out reports/fundamental_picks.md

# Single-stock audit (with optional Screener.in overrides)
python scripts/fundamental_scan.py --ticker LUPIN --industry-pe 32.0 --sales-5y 13 --pat-5y 37 --out reports/lupin.md
```

### Intraday Scanner (`scripts/intraday_scan.py`)
```bash
# Scan all 500 Nifty 500 stocks on 5m/15m
python scripts/intraday_scan.py --universe nifty500 --interval 5m --capital 100000 --risk-pct 1.0

# Scan ALL ~2,200+ EQ-series NSE stocks & save CSV
python scripts/intraday_scan.py --universe all_nse --interval 5m --also-15m --out reports/intraday.csv
```

### Mutual Fund Analyzer & Overlap (`scripts/mf_analyzer.py`)
```bash
python scripts/mf_analyzer.py search "Parag Parikh Flexi Cap" --direct-only
python scripts/mf_analyzer.py analyze --codes 122639 118989 --benchmark ^NSEI --out reports/mf_compare.md
echo '{"Fund A": {"HDFC Bank": 8.1, "Coal India": 5.8}, "Fund B": {"HDFCBANK": 9.2, "Coal India": 3.5}}' | python scripts/mf_analyzer.py overlap --stdin
```

### Strategy Backtester & Monte Carlo Validator (`scripts/backtest_engine.py`)
```bash
# Backtest a built-in skill preset across Nifty 50 (top 10) with 1,000 Monte Carlo runs
python scripts/backtest_engine.py --universe nifty50 --preset railway_line --interval 1d --period 3y --mc-runs 1000

# Backtest a custom user indicator rule on a specific stock and export Markdown/JSON
python scripts/backtest_engine.py --ticker RELIANCE.NS --interval 1d --period 3y --strategy-json '{"name":"RSI Dip","side":"LONG","entry_rules":[{"left":"RSI_14","op":"<","right":35},{"left":"Close","op":">","right":"SMA_200"}],"exit_rules":[],"stop_loss":{"type":"pct","value":3.0},"target":{"type":"rr","value":3.0}}' --out reports/backtest.md
```

---

## Repository Structure

```text
indian-stock-market/
├── SKILL.md                              # Unified Single-Skill router (Fundamental, Tech/SMC, Intraday, MF)
├── README.md                             # Evaluation points, architecture, CLI & FAQ
├── LICENSE                               # MIT License
├── requirements.txt                      # yfinance, pandas, numpy, requests
├── .gitignore                            # Excludes caches, .env, local exports
├── .github/workflows/tests.yml           # Automated GitHub Actions unit tests
├── assets/
│   └── banner.png                        # 1280x640 social preview & README banner
├── examples/
│   ├── sample_fundamental_audit.md       # Mode A2 output sample (LUPIN.NS)
│   ├── sample_intraday_scan.md           # Mode B output sample
│   └── sample_mf_comparison.md           # Mode C output sample
├── references/
│   ├── fundamental-scorecard.md          # 20-pt Fundamental Scorecard & sector floors
│   ├── technical-smc-playbook.md         # 10-pt Classical Technical + SMC + 2% Risk rules
│   ├── intraday-playbook.md              # VWAP, 15m ORB, RVOL & 1% risk sizing
│   ├── mutual-fund-playbook.md           # 20-pt MF Scorecard, overlap & SIP/STP rules
│   └── backtest-playbook.md              # Zero look-ahead, NSE costs, Monte Carlo & regime rules
├── scripts/
│   ├── common.py                         # NSE constituents (nifty50..all_nse), ADX/MACD/OBV/SMC & Live NSE Hybrid
│   ├── tech_smc_scan.py                  # Format 1 & 2 Unified (30-pt) + --tech-only (10-pt) scanner
│   ├── fundamental_scan.py               # Fundamental-only Nifty 500 discovery & single-stock audit
│   ├── intraday_scan.py                  # Broad-NSE 5m/15m intraday scanner & single-stock helper
│   ├── mf_analyzer.py                    # AMFI mfapi.in rolling CAGR/Alpha & overlap engine
│   └── backtest_engine.py                # Mode D strategy backtester & 1,000-run Monte Carlo simulator
└── tests/
    ├── test_skill_math.py                # Core scorecard, intraday & MF unittest suite
    └── test_backtest.py                  # Mode D backtester & Monte Carlo unittest suite
```

---

## FAQ (Frequently Asked Questions)

**1. Is this completely free? Do I need Screener, Kite, or paid API keys?**
Yes, 100% free with zero API keys. It uses `yfinance`, public NSE/Nifty constituent CSVs, `nseindia.com` live quotes (Free Hybrid with automatic Yahoo fallback), and `mfapi.in` for NAV history, paired with web search for Screener.in and brokerage reports.

**2. Does this place automated live trades on Zerodha, Groww, or Dhan?**
No — it is a **decision-support skill** giving you `BUY / WAIT / STOP`, Entry, Mechanical Stop-Loss, `1:3+` Targets, Trailing Exits, and `2%` Risk Quantity so you execute safely yourself.

**3. How does the Free No-Broker Live Hybrid handle `yfinance` lag?**
`yfinance` intraday feeds can lag **15–30 minutes**. For shortlisted/audited stocks, `tech_smc_scan.py` attempts a live `nseindia.com` quote and checks **`30m` + `15m`** structure alongside `1D` + `1W` — and always flags the quote source (`NSE` vs `YF`) so you can confirm live LTP on your broker chart before entering.

**4. Why does it scan all 500 Nifty 500 stocks by default?**
Focusing only on Nifty 50 misses high-growth mid-caps and small-caps (`PEG < 1`, strong `MoS`, `BULL_RAILWAY` breakouts). Defaulting to `nifty500` (with `all_nse` available) covers the core Indian market cleanly.

---

## Running Tests & Disclaimers

Run the built-in `unittest` suite anytime (also runs automatically in GitHub Actions):
```bash
python -m unittest discover -s tests -v
```

- **Educational & Research Tool Only:** Not SEBI-registered investment advice. Consult a SEBI-registered advisor and perform your own due diligence before investing.
- **Brokerage Target Policy:** Named institutional targets (e.g., JP Morgan, Morgan Stanley) are displayed **only** when directly observed in live search output with firm name, rating, target price, and date.

---

## Tags

`indian-stock-market` `nse` `bse` `amfi` `nifty-500` `fundamental-analysis` `technical-analysis` `smart-money-concepts` `intraday-trading` `mutual-funds` `backtesting` `monte-carlo-simulation` `walk-forward-analysis` `algorithmic-trading` `agent-skill`
