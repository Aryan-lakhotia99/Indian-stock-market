"""Strategy Backtester & Monte Carlo Validator (Mode D).

Evaluates user-defined indicator strategies or built-in skill presets on NSE
historical OHLCV data with zero look-ahead bias, realistic NSE transaction costs,
Out-of-Sample validation, Regime breakdown, and 1,000+ run Monte Carlo simulation.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from typing import Any

import numpy as np
import pandas as pd
import yfinance as yf

from common import (
    compute_adx,
    compute_atr,
    compute_macd,
    compute_obv,
    compute_rsi,
    export_report,
    fetch_nse_constituents,
    normalize_nse_ticker,
)

# Built-in presets matching the skill's playbooks
STRATEGY_PRESETS: dict[str, dict[str, Any]] = {
    "rsi_trend_dip": {
        "name": "RSI Dip in Uptrend (RSI < 35 & Close > SMA_200)",
        "side": "LONG",
        "entry_rules": [
            {"left": "RSI_14", "op": "<", "right": 35},
            {"left": "Close", "op": ">", "right": "SMA_200"},
        ],
        "exit_rules": [],
        "stop_loss": {"type": "pct", "value": 3.0},
        "target": {"type": "rr", "value": 3.0},
        "max_hold_bars": 25,
    },
    "ema_crossover": {
        "name": "EMA 9/21 Bullish Crossover + ADX > 20",
        "side": "LONG",
        "entry_rules": [
            {"left": "EMA_9", "op": "crosses_above", "right": "EMA_21"},
            {"left": "ADX_14", "op": ">", "right": 20},
        ],
        "exit_rules": [
            {"left": "EMA_9", "op": "crosses_below", "right": "EMA_21"},
        ],
        "stop_loss": {"type": "atr_mult", "value": 2.0},
        "target": {"type": "rr", "value": 3.0},
        "max_hold_bars": 30,
    },
    "railway_line": {
        "name": "Railway-Line Pullback (EMA_20 > EMA_50 > EMA_200, ADX > 20, 8-EMA Trail)",
        "side": "LONG",
        "entry_rules": [
            {"left": "EMA_20", "op": ">", "right": "EMA_50"},
            {"left": "Close", "op": ">", "right": "EMA_200"},
            {"left": "ADX_14", "op": ">", "right": 20},
            {"left": "RSI_14", "op": ">=", "right": 45},
            {"left": "RSI_14", "op": "<=", "right": 68},
        ],
        "exit_rules": [
            {"left": "Close", "op": "<", "right": "EMA_8"},
        ],
        "stop_loss": {"type": "atr_mult", "value": 2.0},
        "target": {"type": "rr", "value": 3.0},
        "max_hold_bars": 25,
    },
    "orb_vwap": {
        "name": "Intraday VWAP + RVOL >= 1.5 Momentum Breakout",
        "side": "LONG",
        "entry_rules": [
            {"left": "Close", "op": ">", "right": "VWAP"},
            {"left": "RVOL", "op": ">=", "right": 1.5},
            {"left": "RSI_14", "op": ">", "right": 55},
        ],
        "exit_rules": [
            {"left": "Close", "op": "<", "right": "VWAP"},
        ],
        "stop_loss": {"type": "atr_mult", "value": 1.5},
        "target": {"type": "rr", "value": 2.0},
        "max_hold_bars": 12,
    },
}


def _compute_supertrend(df: pd.DataFrame, period: int = 10, mult: float = 3.0) -> pd.Series:
    """Compute SuperTrend line for trend-following rule checks."""
    atr = compute_atr(df, period=period).fillna(0.0)
    hl2 = (df["High"] + df["Low"]) / 2.0
    upper = hl2 + mult * atr
    lower = hl2 - mult * atr

    st = pd.Series(index=df.index, dtype=float)
    in_uptrend = True
    for i in range(len(df)):
        if i == 0:
            st.iloc[i] = lower.iloc[i]
            continue
        prev_st = st.iloc[i - 1]
        if df["Close"].iloc[i] > upper.iloc[i - 1]:
            in_uptrend = True
        elif df["Close"].iloc[i] < lower.iloc[i - 1]:
            in_uptrend = False

        if in_uptrend:
            val = max(lower.iloc[i], prev_st) if df["Close"].iloc[i - 1] >= prev_st else lower.iloc[i]
            st.iloc[i] = val
        else:
            val = min(upper.iloc[i], prev_st) if df["Close"].iloc[i - 1] <= prev_st else upper.iloc[i]
            st.iloc[i] = val
    return st


def _resolve_series(df: pd.DataFrame, token: Any, cache: dict[str, pd.Series]) -> pd.Series:
    """Resolve an indicator token (e.g. 'RSI_14', 'EMA_20', 'Close', or numeric constant) into a Series."""
    if isinstance(token, (int, float)):
        return pd.Series(float(token), index=df.index)

    key = str(token).strip()
    upper = key.upper()
    if upper in cache:
        return cache[upper]

    # Raw OHLCV columns
    col_map = {"CLOSE": "Close", "OPEN": "Open", "HIGH": "High", "LOW": "Low", "VOLUME": "Volume"}
    if upper in col_map:
        s = df[col_map[upper]].astype(float)
        cache[upper] = s
        return s

    # Dynamic SMA_<n> / EMA_<n> / RSI_<n> / ATR_<n> / ADX_<n> / VOL_SMA_<n>
    if m := re.fullmatch(r"SMA_(\d+)", upper):
        s = df["Close"].rolling(int(m.group(1))).mean()
    elif m := re.fullmatch(r"EMA_(\d+)", upper):
        s = df["Close"].ewm(span=int(m.group(1)), adjust=False).mean()
    elif m := re.fullmatch(r"RSI(?:_(\d+))?", upper):
        p = int(m.group(1)) if m.group(1) else 14
        s = compute_rsi(df["Close"], period=p)
    elif m := re.fullmatch(r"ATR(?:_(\d+))?", upper):
        p = int(m.group(1)) if m.group(1) else 14
        s = compute_atr(df, period=p)
    elif m := re.fullmatch(r"ADX(?:_(\d+))?", upper):
        p = int(m.group(1)) if m.group(1) else 14
        adx, pdi, mdi = compute_adx(df, period=p)
        cache[upper] = adx
        cache["PLUS_DI"] = pdi
        cache["MINUS_DI"] = mdi
        return adx
    elif upper in ("PLUS_DI", "MINUS_DI"):
        adx, pdi, mdi = compute_adx(df, period=14)
        cache["ADX_14"] = adx
        cache["PLUS_DI"] = pdi
        cache["MINUS_DI"] = mdi
        return cache[upper]
    elif upper in ("MACD", "MACD_SIGNAL", "MACD_HIST"):
        macd_line, sig_line, hist = compute_macd(df["Close"])
        cache["MACD"] = macd_line
        cache["MACD_SIGNAL"] = sig_line
        cache["MACD_HIST"] = hist
        return cache[upper]
    elif upper in ("STOCH_K", "STOCH_D"):
        low14 = df["Low"].rolling(14).min()
        high14 = df["High"].rolling(14).max()
        k = 100.0 * (df["Close"] - low14) / (high14 - low14).replace(0, np.nan)
        d = k.rolling(3).mean()
        cache["STOCH_K"] = k
        cache["STOCH_D"] = d
        return cache[upper]
    elif m := re.fullmatch(r"BB_(UPPER|MID|LOWER)(?:_(\d+))?", upper):
        p = int(m.group(2)) if m.group(2) else 20
        mid = df["Close"].rolling(p).mean()
        std = df["Close"].rolling(p).std()
        cache[f"BB_MID_{p}"] = mid
        cache[f"BB_UPPER_{p}"] = mid + 2.0 * std
        cache[f"BB_LOWER_{p}"] = mid - 2.0 * std
        if m.group(2) is None:
            cache["BB_MID"], cache["BB_UPPER"], cache["BB_LOWER"] = mid, mid + 2.0 * std, mid - 2.0 * std
        s = cache[upper]
    elif m := re.fullmatch(r"SUPERTREND(?:_(\d+)_([\d.]+))?", upper):
        p = int(m.group(1)) if m.group(1) else 10
        mult = float(m.group(2)) if m.group(2) else 3.0
        s = _compute_supertrend(df, period=p, mult=mult)
    elif upper == "OBV":
        s = compute_obv(df)
    elif m := re.fullmatch(r"VOL_SMA_(\d+)", upper):
        s = df["Volume"].rolling(int(m.group(1))).mean()
    elif upper == "RVOL":
        vol_sma = df["Volume"].rolling(20, min_periods=5).mean().replace(0, np.nan)
        s = df["Volume"] / vol_sma
    elif upper == "VWAP":
        typical = (df["High"] + df["Low"] + df["Close"]) / 3.0
        pv = typical * df["Volume"]
        dates = df.index.date
        s = pv.groupby(dates).cumsum() / df["Volume"].groupby(dates).cumsum().replace(0, np.nan)
    else:
        raise ValueError(f"Unsupported indicator token: '{key}'")

    cache[upper] = s
    return s


def _eval_rule_group(df: pd.DataFrame, rules: list[dict[str, Any]], cache: dict[str, pd.Series]) -> pd.Series:
    """Evaluate a list of ANDed condition dicts into a boolean Series."""
    if not rules:
        return pd.Series(False, index=df.index)

    combined = pd.Series(True, index=df.index)
    for rule in rules:
        left = _resolve_series(df, rule["left"], cache)
        right = _resolve_series(df, rule["right"], cache)
        op = rule["op"].strip().lower()

        if op == ">":
            cond = left > right
        elif op == ">=":
            cond = left >= right
        elif op == "<":
            cond = left < right
        elif op == "<=":
            cond = left <= right
        elif op == "==":
            cond = left == right
        elif op == "crosses_above":
            cond = (left > right) & (left.shift(1) <= right.shift(1))
        elif op == "crosses_below":
            cond = (left < right) & (left.shift(1) >= right.shift(1))
        else:
            raise ValueError(f"Unsupported operator: '{op}'")

        combined = combined & cond.fillna(False)
    return combined


def run_backtest_on_df(
    ticker: str,
    df: pd.DataFrame,
    strategy: dict[str, Any],
    capital: float = 100000.0,
    risk_pct: float = 2.0,
    cost_pct: float = 0.15,
) -> list[dict[str, Any]]:
    """Simulate a strategy bar-by-bar with zero look-ahead bias (signal bar t -> fill Open[t+1])."""
    if df is None or len(df) < 30:
        return []

    clean = df.dropna(subset=["Open", "High", "Low", "Close"]).copy()
    if "Volume" not in clean.columns:
        clean["Volume"] = 0.0

    cache: dict[str, pd.Series] = {}
    entry_sig = _eval_rule_group(clean, strategy.get("entry_rules", []), cache)
    exit_rules = strategy.get("exit_rules", [])
    exit_sig = _eval_rule_group(clean, exit_rules, cache) if exit_rules else pd.Series(False, index=clean.index)

    # Pre-compute regime context series for post-backtest case analysis
    sma200 = _resolve_series(clean, "SMA_200", cache)
    adx14 = _resolve_series(clean, "ADX_14", cache)
    atr14 = _resolve_series(clean, "ATR_14", cache)

    side = strategy.get("side", "LONG").upper()
    sl_cfg = strategy.get("stop_loss", {"type": "pct", "value": 3.0})
    tp_cfg = strategy.get("target", {"type": "rr", "value": 3.0})
    max_hold = int(strategy.get("max_hold_bars", 30))

    trades: list[dict[str, Any]] = []
    n = len(clean)
    i = 1
    while i < n - 1:
        # Signal evaluated on completed bar i -> execute at Open[i + 1]
        if not bool(entry_sig.iloc[i]):
            i += 1
            continue

        entry_idx = i + 1
        entry_price = float(clean["Open"].iloc[entry_idx])
        if entry_price <= 0 or math.isnan(entry_price):
            i += 1
            continue

        atr_val = float(atr14.iloc[i]) if pd.notna(atr14.iloc[i]) and atr14.iloc[i] > 0 else entry_price * 0.02

        # Compute Stop-Loss price
        if sl_cfg["type"] == "atr_mult":
            risk_per_share = float(sl_cfg["value"]) * atr_val
        else:
            risk_per_share = entry_price * (float(sl_cfg["value"]) / 100.0)
        risk_per_share = max(risk_per_share, entry_price * 0.002)

        sl_price = entry_price - risk_per_share if side == "LONG" else entry_price + risk_per_share

        # Compute Target price
        if tp_cfg["type"] == "rr":
            reward_per_share = risk_per_share * float(tp_cfg["value"])
        elif tp_cfg["type"] == "atr_mult":
            reward_per_share = float(tp_cfg["value"]) * atr_val
        else:
            reward_per_share = entry_price * (float(tp_cfg["value"]) / 100.0)
        tp_price = entry_price + reward_per_share if side == "LONG" else entry_price - reward_per_share

        # Regime tags at entry signal bar i
        bull_regime = bool(pd.notna(sma200.iloc[i]) and clean["Close"].iloc[i] > sma200.iloc[i])
        trending_regime = bool(pd.notna(adx14.iloc[i]) and adx14.iloc[i] > 20.0)

        exit_price = None
        exit_idx = min(entry_idx + max_hold, n - 1)
        exit_reason = "TIME_STOP"

        for j in range(entry_idx, min(entry_idx + max_hold + 1, n)):
            hi = float(clean["High"].iloc[j])
            lo = float(clean["Low"].iloc[j])

            if side == "LONG":
                hit_sl = lo <= sl_price
                hit_tp = hi >= tp_price
                # Conservative tie-breaker: assume SL hit first if both touched on same bar
                if hit_sl:
                    exit_price, exit_idx, exit_reason = sl_price, j, "STOP_LOSS"
                    break
                if hit_tp:
                    exit_price, exit_idx, exit_reason = tp_price, j, "TARGET"
                    break
            else:
                hit_sl = hi >= sl_price
                hit_tp = lo <= tp_price
                if hit_sl:
                    exit_price, exit_idx, exit_reason = sl_price, j, "STOP_LOSS"
                    break
                if hit_tp:
                    exit_price, exit_idx, exit_reason = tp_price, j, "TARGET"
                    break

            # Rule-based exit on completed bar j -> fill at Open[j + 1]
            if j < n - 1 and bool(exit_sig.iloc[j]):
                exit_price = float(clean["Open"].iloc[j + 1])
                exit_idx = j + 1
                exit_reason = "EXIT_RULE"
                break

        if exit_price is None:
            exit_price = float(clean["Close"].iloc[exit_idx])

        raw_ret_pct = ((exit_price / entry_price) - 1.0) * 100.0 if side == "LONG" else ((entry_price / exit_price) - 1.0) * 100.0
        net_ret_pct = raw_ret_pct - cost_pct
        sl_pct = (risk_per_share / entry_price) * 100.0
        r_mult = net_ret_pct / max(sl_pct, 0.1)

        trades.append(
            {
                "ticker": ticker,
                "entry_date": str(clean.index[entry_idx])[:16],
                "exit_date": str(clean.index[exit_idx])[:16],
                "entry_price": round(entry_price, 2),
                "exit_price": round(exit_price, 2),
                "sl_price": round(sl_price, 2),
                "tp_price": round(tp_price, 2),
                "exit_reason": exit_reason,
                "gross_ret_pct": round(raw_ret_pct, 3),
                "net_ret_pct": round(net_ret_pct, 3),
                "r_multiple": round(r_mult, 3),
                "bars_held": exit_idx - entry_idx + 1,
                "trend_regime": "BULL (Above 200SMA)" if bull_regime else "BEAR (Below 200SMA)",
                "adx_regime": "TRENDING (ADX>20)" if trending_regime else "SIDEWAYS (ADX<=20)",
            }
        )
        i = exit_idx + 1

    return trades


def run_monte_carlo(
    trades: list[dict[str, Any]],
    capital: float = 100000.0,
    risk_pct: float = 2.0,
    n_sims: int = 1000,
    slippage_jitter_pct: float = 0.02,
    seed: int = 42,
) -> dict[str, Any]:
    """Run Monte Carlo bootstrap simulation over trade R-multiples with slippage jitter."""
    if not trades:
        return {
            "runs": n_sims,
            "prob_profit_pct": 0.0,
            "prob_loss_pct": 100.0,
            "median_return_pct": 0.0,
            "p10_return_pct": 0.0,
            "p90_return_pct": 0.0,
            "mc_95_max_dd_pct": 0.0,
            "risk_of_ruin_20pct": 0.0,
        }

    rng = np.random.default_rng(seed)
    r_vals = np.array([t["r_multiple"] for t in trades], dtype=float)
    n_trades = len(r_vals)
    risk_frac = risk_pct / 100.0

    # Matrix of shape (n_sims, n_trades) of resampled R-multiples + small execution noise
    idx_matrix = rng.integers(0, n_trades, size=(n_sims, n_trades))
    sampled_r = r_vals[idx_matrix] + rng.normal(0.0, slippage_jitter_pct * 2.5, size=(n_sims, n_trades))

    # Compounded equity paths
    step_mult = np.clip(1.0 + sampled_r * risk_frac, 0.1, None)
    eq_paths = capital * np.cumprod(step_mult, axis=1)
    eq_with_start = np.hstack([np.full((n_sims, 1), capital), eq_paths])

    final_returns = (eq_paths[:, -1] / capital - 1.0) * 100.0
    peaks = np.maximum.accumulate(eq_with_start, axis=1)
    drawdowns = (peaks - eq_with_start) / peaks * 100.0
    max_dds = drawdowns.max(axis=1)

    prob_profit = float(np.mean(final_returns > 0.0) * 100.0)
    return {
        "runs": n_sims,
        "prob_profit_pct": round(prob_profit, 1),
        "prob_loss_pct": round(100.0 - prob_profit, 1),
        "median_return_pct": round(float(np.median(final_returns)), 2),
        "p10_return_pct": round(float(np.percentile(final_returns, 10)), 2),
        "p90_return_pct": round(float(np.percentile(final_returns, 90)), 2),
        "mc_95_max_dd_pct": round(float(np.percentile(max_dds, 95)), 2),
        "risk_of_ruin_20pct": round(float(np.mean(max_dds >= 20.0) * 100.0), 1),
    }


def summarize_trades(trades: list[dict[str, Any]], capital: float = 100000.0, risk_pct: float = 2.0) -> dict[str, Any]:
    """Compute core backtest performance metrics from a list of executed trades."""
    if not trades:
        return {
            "total_trades": 0,
            "win_rate_pct": 0.0,
            "profit_factor": 0.0,
            "expectancy_r": 0.0,
            "avg_net_ret_pct": 0.0,
            "net_return_pct": 0.0,
            "max_drawdown_pct": 0.0,
        }

    r_vals = [t["r_multiple"] for t in trades]
    net_rets = [t["net_ret_pct"] for t in trades]
    wins = [r for r in r_vals if r > 0]
    losses = [abs(r) for r in r_vals if r <= 0]

    win_rate = len(wins) / len(r_vals) * 100.0
    gross_win = sum(wins)
    gross_loss = sum(losses)
    profit_factor = (gross_win / gross_loss) if gross_loss > 0 else (99.0 if gross_win > 0 else 0.0)
    expectancy_r = float(np.mean(r_vals))

    eq = capital
    peak = capital
    max_dd = 0.0
    for r in r_vals:
        eq *= max(1.0 + r * (risk_pct / 100.0), 0.1)
        peak = max(peak, eq)
        max_dd = max(max_dd, (peak - eq) / peak * 100.0)

    return {
        "total_trades": len(trades),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": round(win_rate, 1),
        "profit_factor": round(profit_factor, 2),
        "expectancy_r": round(expectancy_r, 3),
        "avg_net_ret_pct": round(float(np.mean(net_rets)), 2),
        "net_return_pct": round((eq / capital - 1.0) * 100.0, 2),
        "max_drawdown_pct": round(max_dd, 2),
    }


def evaluate_strategy(
    tickers: list[str],
    strategy: dict[str, Any],
    interval: str = "1d",
    period: str = "3y",
    capital: float = 100000.0,
    risk_pct: float = 2.0,
    cost_pct: float | None = None,
    mc_runs: int = 1000,
) -> dict[str, Any]:
    """Run full backtest + Out-of-Sample check + Regime breakdown + Monte Carlo across tickers."""
    if cost_pct is None:
        cost_pct = 0.06 if interval in ("5m", "15m", "30m", "1h") else 0.15

    all_trades: list[dict[str, Any]] = []
    date_ranges: list[tuple[str, str]] = []
    for sym in tickers:
        norm = normalize_nse_ticker(sym)
        df = yf.Ticker(norm).history(period=period, interval=interval, auto_adjust=True)
        if df is None or df.empty:
            continue
        date_ranges.append((str(df.index[0])[:10], str(df.index[-1])[:10]))
        all_trades.extend(run_backtest_on_df(norm, df, strategy, capital=capital, risk_pct=risk_pct, cost_pct=cost_pct))

    # Sort chronologically for accurate equity curve & Walk-Forward split
    all_trades.sort(key=lambda x: x["entry_date"])
    overall = summarize_trades(all_trades, capital=capital, risk_pct=risk_pct)
    mc = run_monte_carlo(all_trades, capital=capital, risk_pct=risk_pct, n_sims=mc_runs)

    # 70/30 In-Sample vs Out-of-Sample split
    split_idx = int(len(all_trades) * 0.7)
    is_stats = summarize_trades(all_trades[:split_idx], capital=capital, risk_pct=risk_pct) if split_idx > 0 else {}
    oos_stats = summarize_trades(all_trades[split_idx:], capital=capital, risk_pct=risk_pct) if split_idx < len(all_trades) else {}

    # Majority-Profitable Case Breakdown by Market Regime
    regime_cases: dict[str, dict[str, Any]] = {}
    for label in (
        "BULL (Above 200SMA)",
        "BEAR (Below 200SMA)",
        "TRENDING (ADX>20)",
        "SIDEWAYS (ADX<=20)",
    ):
        sub = [t for t in all_trades if t["trend_regime"] == label or t["adx_regime"] == label]
        if sub:
            s_stats = summarize_trades(sub, capital=capital, risk_pct=risk_pct)
            s_mc = run_monte_carlo(sub, capital=capital, risk_pct=risk_pct, n_sims=min(500, mc_runs))
            regime_cases[label] = {
                **s_stats,
                "prob_profit_pct": s_mc["prob_profit_pct"],
                "majority_profitable": s_mc["prob_profit_pct"] > 50.0 and s_stats["expectancy_r"] > 0,
            }

    # Plain-English Verdict
    n_tr = overall["total_trades"]
    p_prof = mc["prob_profit_pct"]
    exp_r = overall["expectancy_r"]
    pf = overall["profit_factor"]
    if n_tr >= 20 and p_prof >= 60.0 and exp_r > 0 and pf > 1.2:
        verdict = "PASS — EDGE CONFIRMED (Probability of Profit > Loss)"
    elif p_prof > 50.0 and exp_r > 0 and pf > 1.0:
        verdict = "MARGINAL / CONDITIONAL EDGE (Filter by Best Regime or Increase Sample)"
    else:
        verdict = "FAIL — AVOID / NEGATIVE EDGE (Probability of Loss Too High)"

    start_d = min(r[0] for r in date_ranges) if date_ranges else "N/A"
    end_d = max(r[1] for r in date_ranges) if date_ranges else "N/A"

    return {
        "strategy_name": strategy.get("name", "Custom User Strategy"),
        "tickers": [normalize_nse_ticker(t) for t in tickers],
        "interval": interval,
        "period": period,
        "date_range": f"{start_d} to {end_d}",
        "capital": capital,
        "risk_pct": risk_pct,
        "cost_pct": cost_pct,
        "overall": overall,
        "monte_carlo": mc,
        "in_sample_70pct": is_stats,
        "out_of_sample_30pct": oos_stats,
        "regime_cases": regime_cases,
        "verdict": verdict,
        "sample_trades": all_trades[-10:],
    }


def _print_report(res: dict[str, Any]) -> None:
    o = res["overall"]
    mc = res["monte_carlo"]
    print("=" * 96)
    print(f"MODE D — BACKTEST & MONTE CARLO REPORT: {res['strategy_name']}")
    print(
        f"Tickers: {', '.join(res['tickers'][:6])}{'...' if len(res['tickers']) > 6 else ''} | "
        f"Timeframe: {res['interval']} ({res['date_range']}) | NSE Cost+Slippage: {res['cost_pct']}%/trade"
    )
    print(f"VERDICT: {res['verdict']}")
    print("-" * 96)
    print(
        f"Historical Backtest: Trades={o['total_trades']} (W:{o.get('wins', 0)} / L:{o.get('losses', 0)}) | "
        f"Win Rate={o['win_rate_pct']}% | Profit Factor={o['profit_factor']} | "
        f"Expectancy={o['expectancy_r']}R | Net Return={o['net_return_pct']}% | Max DD=-{o['max_drawdown_pct']}%"
    )
    print(
        f"Monte Carlo ({mc['runs']} runs): P(Profit)={mc['prob_profit_pct']}% vs P(Loss)={mc['prob_loss_pct']}% | "
        f"Median Return={mc['median_return_pct']}% (Range P10..P90: {mc['p10_return_pct']}% to {mc['p90_return_pct']}%) | "
        f"95% Worst DD=-{mc['mc_95_max_dd_pct']}% | Ruin Risk(>=20% DD)={mc['risk_of_ruin_20pct']}%"
    )
    if res["in_sample_70pct"] and res["out_of_sample_30pct"]:
        ins, oos = res["in_sample_70pct"], res["out_of_sample_30pct"]
        print(
            f"Walk-Forward Check: Older 70% ({ins['total_trades']} tr, PF {ins['profit_factor']}, Exp {ins['expectancy_r']}R) "
            f"-> Recent 30% ({oos['total_trades']} tr, PF {oos['profit_factor']}, Exp {oos['expectancy_r']}R)"
        )
    if res["regime_cases"]:
        print("\nWHICH MARKET CASES GIVE PROBABILITY OF PROFIT > LOSS:")
        for label, c in res["regime_cases"].items():
            tag = "PROFITABLE" if c["majority_profitable"] else "WEAK/AVOID"
            print(
                f"  - {label:<22}: {c['total_trades']:>3} trades | Win {c['win_rate_pct']:>5}% | "
                f"PF {c['profit_factor']:>4} | P(Profit)={c['prob_profit_pct']:>5}% [{tag}]"
            )
    print("=" * 96)


def main() -> None:
    parser = argparse.ArgumentParser(description="Mode D: NSE Strategy Backtester & Monte Carlo Simulator")
    parser.add_argument("--ticker", help="Single NSE ticker (e.g. RELIANCE.NS)")
    parser.add_argument("--tickers", nargs="+", help="Multiple NSE tickers")
    parser.add_argument("--universe", choices=["nifty50", "nifty100"], help="Scan preset basket (top 10 liquid)")
    parser.add_argument("--preset", choices=list(STRATEGY_PRESETS.keys()), help="Built-in skill strategy preset")
    parser.add_argument("--strategy-json", help="Custom JSON strategy rule specification")
    parser.add_argument("--strategy-file", help="Path to JSON file containing strategy rule specification")
    parser.add_argument("--interval", default="1d", choices=["5m", "15m", "1h", "1d", "1wk"])
    parser.add_argument("--period", default=None, help="History period (default: 3y for daily, 60d for intraday)")
    parser.add_argument("--capital", type=float, default=100000.0)
    parser.add_argument("--risk-pct", type=float, default=2.0)
    parser.add_argument("--cost-pct", type=float, default=None)
    parser.add_argument("--mc-runs", type=int, default=1000)
    parser.add_argument("--json", action="store_true", dest="as_json")
    parser.add_argument("--out", help="Optional output file (.json or .md)")
    args = parser.parse_args()

    if args.preset:
        strategy = STRATEGY_PRESETS[args.preset]
    elif args.strategy_json:
        strategy = json.loads(args.strategy_json)
    elif args.strategy_file:
        with open(args.strategy_file, encoding="utf-8") as fh:
            strategy = json.load(fh)
    else:
        raise SystemExit("Provide either --preset, --strategy-json, or --strategy-file.")

    if args.ticker:
        tickers = [args.ticker]
    elif args.tickers:
        tickers = args.tickers
    elif args.universe:
        tickers = [x["ticker"] for x in fetch_nse_constituents(args.universe)[:10]]
    else:
        tickers = ["RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "ICICIBANK.NS", "INFY.NS"]

    period = args.period or ("60d" if args.interval in ("5m", "15m", "30m", "1h") else "3y")
    res = evaluate_strategy(
        tickers=tickers,
        strategy=strategy,
        interval=args.interval,
        period=period,
        capital=args.capital,
        risk_pct=args.risk_pct,
        cost_pct=args.cost_pct,
        mc_runs=args.mc_runs,
    )

    if args.out:
        export_report(res, args.out)
    if args.as_json:
        print(json.dumps(res, indent=2))
    else:
        _print_report(res)


if __name__ == "__main__":
    main()
