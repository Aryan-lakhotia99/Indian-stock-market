"""Institutional Causal Backtest & Validation Engine for Indian Equities.

Fixes the bugs audited in root backtests:
1. Causal HTF alignment (`label='right', closed='right'` + `.shift(1)` — zero EOD/15m lookahead).
2. Exact split-qty partial-exit accounting (50% booked at +1R/+1.5R, 50% trailed — never double-counted).
3. Exact post-SEBI-Oct-2024 / Budget-2026 Indian statutory charges (Delivery & MIS) + Square-Root Impact.
4. Purged & Embargoed Walk-Forward splits, Deflated Sharpe Ratio (DSR), and Block-Bootstrap Monte Carlo (P95 MaxDD).
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd


def resample_htf_causal(df_5m: pd.DataFrame, rule: str = "15min") -> pd.DataFrame:
    """Resample 5m bars to HTF cleanly with right-labeled closed bars shifted by 1 to prevent lookahead."""
    agg = df_5m.resample(rule, label="right", closed="right").agg({
        "Open": "first",
        "High": "max",
        "Low": "min",
        "Close": "last",
        "Volume": "sum",
    }).dropna()
    return agg.shift(1)


def compute_indian_equity_charges(
    buy_val: float,
    sell_val: float,
    mode: str = "MIS",
    flat_brok: float = 0.0,
) -> float:
    """Exact 2026 Indian statutory + brokerage charges (NSE Cash Delivery or MIS)."""
    total_tv = buy_val + sell_val
    if total_tv <= 0:
        return 0.0

    if mode.upper() == "MIS":
        if flat_brok > 0:
            brok = (flat_brok if buy_val > 0 else 0.0) + (flat_brok if sell_val > 0 else 0.0)
        else:
            brok = (min(20.0, 0.0003 * buy_val) if buy_val > 0 else 0.0) + (min(20.0, 0.0003 * sell_val) if sell_val > 0 else 0.0)
        stt = 0.00025 * sell_val
        stamp = 0.00003 * buy_val
        dp = 0.0
    else:
        brok = (flat_brok * 2.0) if flat_brok > 0 else 0.0
        stt = 0.001 * total_tv
        stamp = 0.00015 * buy_val
        dp = 15.34 if sell_val > 0 else 0.0  # Rs 13 + 18% GST per scrip sell

    exch_ipft = 0.0000307 * total_tv  # 0.00297% NSE + 0.0001% IPFT
    sebi = 0.000001 * total_tv
    gst = 0.18 * (brok + exch_ipft + sebi)
    return round(brok + stt + exch_ipft + sebi + stamp + dp + gst, 2)


def compute_market_impact(qty: int, price: float, adv_shares: float, yz_vol: float = 0.30) -> float:
    """Square-root market impact slippage (per side, in INR per share)."""
    if qty <= 0 or adv_shares <= 0:
        return price * 0.0005
    participation = min(0.25, qty / max(adv_shares, 1.0))
    daily_vol = max(0.005, yz_vol / math.sqrt(252.0))
    frac = max(0.0005, 0.5 * daily_vol * math.sqrt(participation))
    return round(price * frac, 4)


def simulate_split_exit_trade(
    entry: float,
    sl: float,
    qty: int,
    direction: int,
    bars: pd.DataFrame,
    partial_rr: float = 1.5,
    mode: str = "MIS",
) -> dict[str, Any]:
    """Simulate a trade with exact split-qty accounting (50% at partial_rr, 50% on BE/SL/EOD)."""
    if qty <= 0 or bars.empty:
        return {"gross_pnl": 0.0, "charges": 0.0, "net_pnl": 0.0, "r_multiple": 0.0}

    risk_per_sh = max(abs(entry - sl), 1e-4)
    t1 = entry + direction * partial_rr * risk_per_sh
    half1 = qty // 2
    half2 = qty - half1
    scaled = False
    active_sl = sl
    realized_gross = 0.0
    sell_tv = 0.0
    buy_tv = entry * qty if direction == 1 else 0.0
    if direction == -1:
        sell_tv += entry * qty

    exit_px = float(bars["Close"].iloc[-1])
    exit_reason = "EOD"

    for _, bar in bars.iterrows():
        hi, lo = float(bar["High"]), float(bar["Low"])
        # Check SL first (conservative intrabar ordering)
        hit_sl = (lo <= active_sl) if direction == 1 else (hi >= active_sl)
        if hit_sl:
            rem = half2 if scaled else qty
            realized_gross += (active_sl - entry) * rem * direction
            if direction == 1:
                sell_tv += active_sl * rem
            else:
                buy_tv += active_sl * rem
            exit_px = active_sl
            exit_reason = "BE_TRAIL" if scaled else "SL"
            rem_left = 0
            break

        # Check partial target if not yet scaled
        if not scaled and half1 > 0:
            hit_t1 = (hi >= t1) if direction == 1 else (lo <= t1)
            if hit_t1:
                realized_gross += (t1 - entry) * half1 * direction
                if direction == 1:
                    sell_tv += t1 * half1
                else:
                    buy_tv += t1 * half1
                scaled = True
                active_sl = entry  # Move remaining SL to breakeven
    else:
        rem_left = half2 if scaled else qty
        realized_gross += (exit_px - entry) * rem_left * direction
        if direction == 1:
            sell_tv += exit_px * rem_left
        else:
            buy_tv += exit_px * rem_left

    charges = compute_indian_equity_charges(buy_tv, sell_tv, mode=mode)
    net_pnl = round(realized_gross - charges, 2)
    r_mult = round(net_pnl / (risk_per_sh * qty), 3)
    return {
        "gross_pnl": round(realized_gross, 2),
        "charges": charges,
        "net_pnl": net_pnl,
        "r_multiple": r_mult,
        "scaled": scaled,
        "exit_px": round(exit_px, 2),
        "exit_reason": exit_reason,
    }


def purged_walk_forward_splits(
    n_samples: int,
    train_len: int = 180,
    test_len: int = 45,
    embargo: int = 5,
) -> list[tuple[slice, slice]]:
    """Generate Purged & Embargoed Walk-Forward (train, test) index slices."""
    splits: list[tuple[slice, slice]] = []
    start = 0
    while start + train_len + embargo + test_len <= n_samples:
        tr_end = start + train_len
        te_start = tr_end + embargo
        te_end = te_start + test_len
        splits.append((slice(start, tr_end), slice(te_start, te_end)))
        start += test_len
    return splits


def compute_deflated_sharpe(
    sharpe_sr: float,
    n_obs: int,
    n_trials: int = 1,
    skew: float = 0.0,
    kurt: float = 3.0,
) -> float:
    """Compute Deflated Sharpe Ratio (Bailey & López de Prado) accounting for multiple testing."""
    if n_obs <= 2 or sharpe_sr <= 0:
        return 0.0
    euler = 0.5772156649
    if n_trials <= 1:
        sr_star = 0.0
    else:
        z1 = math.sqrt(2.0 * math.log(n_trials))
        z2 = math.sqrt(2.0 * math.log(n_trials * math.e))
        sr_star = ((1.0 - euler) * z1 + euler * z2) / math.sqrt(max(n_obs - 1, 1))
    denom_sq = max(1e-6, 1.0 - skew * sharpe_sr + ((kurt - 1.0) / 4.0) * (sharpe_sr ** 2))
    z = (sharpe_sr - sr_star) * math.sqrt(n_obs - 1) / math.sqrt(denom_sq)
    return round(0.5 * (1.0 + math.erf(z / math.sqrt(2.0))), 4)


def block_bootstrap_max_dd(
    trade_pnls: list[float],
    n_paths: int = 1000,
    block_size: int = 5,
    seed: int = 42,
) -> dict[str, float]:
    """Run block-bootstrap Monte Carlo on trade PnLs to estimate P50 and P95 Max Drawdown."""
    arr = np.asarray(trade_pnls, dtype=float)
    n = len(arr)
    if n == 0:
        return {"p50_max_dd": 0.0, "p95_max_dd": 0.0}
    rng = np.random.default_rng(seed)
    b = max(1, min(block_size, n))
    n_blocks = int(math.ceil(n / b))
    max_dds = np.empty(n_paths, dtype=float)
    for p in range(n_paths):
        starts = rng.integers(0, max(1, n - b + 1), size=n_blocks)
        path = np.concatenate([arr[s : s + b] for s in starts])[:n]
        eq = np.cumsum(path)
        peak = np.maximum.accumulate(np.insert(eq, 0, 0.0))[1:]
        dd = np.min(eq - peak)
        max_dds[p] = dd
    return {
        "p50_max_dd": round(float(np.percentile(max_dds, 50)), 2),
        "p95_max_dd": round(float(np.percentile(max_dds, 5)), 2),  # 5th pct of negative DD = worst 95% bound
    }
