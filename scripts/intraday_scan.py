"""Strict 8-Layer NSE Intraday Analysis, 100-Point Confluence & Smart Exit Engine (Mode B)."""

from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, time as dt_time
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import yfinance as yf

from common import (
    compute_adx,
    compute_atr,
    compute_macd,
    compute_obv,
    compute_rsi,
    detect_candlestick_patterns,
    export_report,
    fetch_nse_constituents,
    fetch_nse_live_quote,
    normalize_nse_ticker,
)

IST = ZoneInfo("Asia/Kolkata")

SECTOR_INDEX_MAP: dict[str, str] = {
    "financial services": "^NSEBANK",
    "bank": "^NSEBANK",
    "information technology": "^CNXIT",
    "healthcare": "^CNXPHARMA",
    "pharma": "^CNXPHARMA",
    "metals": "^CNXMETAL",
    "mining": "^CNXMETAL",
    "automobile": "^CNXAUTO",
    "auto": "^CNXAUTO",
    "oil": "^CNXENERGY",
    "gas": "^CNXENERGY",
    "power": "^CNXENERGY",
    "energy": "^CNXENERGY",
    "fast moving consumer goods": "^CNXFMCG",
    "fmcg": "^CNXFMCG",
    "realty": "^CNXREALTY",
}


def _to_ist(df: pd.DataFrame) -> pd.DataFrame:
    """Ensure OHLCV index is localized/converted to Asia/Kolkata (IST)."""
    out = df.copy()
    if out.index.tz is None:
        # Naive intraday timestamps in NSE CSVs/tests are typically already IST (09:15-15:30)
        hours = pd.Series(out.index).dt.hour
        if (hours >= 9).all() and (hours <= 16).all():
            out.index = out.index.tz_localize("Asia/Kolkata")
        else:
            out.index = out.index.tz_localize("UTC").tz_convert("Asia/Kolkata")
    else:
        out.index = out.index.tz_convert("Asia/Kolkata")
    return out


def map_sector_index(industry: str) -> str:
    """Map an NSE industry string to its corresponding NIFTY sector index ticker."""
    low = (industry or "").lower()
    for key, idx in SECTOR_INDEX_MAP.items():
        if key in low:
            return idx
    return "^NSEI"


def evaluate_session_clock(
    check_time: dt_time | None = None,
    allow_midday_pullbacks: bool = False,
    ignore_clock: bool = False,
) -> dict[str, Any]:
    """
    Evaluate strict IST NSE intraday session gate.

    Windows:
      09:15 - 09:30 : OBSERVATION_AND_MAPPING (NO ENTRIES)
      09:30 - 11:15 : WINDOW_1_MORNING_PRIME (breakout & pullback allowed)
      11:15 - 13:15 : MIDDAY_CHOP_BLACKOUT (no breakouts; optional gated pullbacks)
      13:15 - 14:30 : WINDOW_2_AFTERNOON_MOMENTUM (breakout & trend allowed)
      14:30 - 15:05 : MANAGEMENT_ONLY (NO NEW ENTRIES; trail stops)
      15:05 - 15:30 : HARD_SQUARE_OFF (mandatory manual MIS exit)
    """
    now_ist = datetime.now(IST)
    t = check_time or now_ist.time()

    if ignore_clock:
        return {
            "time_ist": t.strftime("%H:%M"),
            "phase": "CLOCK_BYPASSED",
            "entries_allowed": True,
            "breakouts_allowed": True,
            "square_off_now": False,
            "guidance": "Clock gate bypassed explicitly (--ignore-clock).",
        }

    if t < dt_time(9, 15) or t >= dt_time(15, 30):
        return {
            "time_ist": t.strftime("%H:%M"),
            "phase": "POST_MARKET_ANALYSIS",
            "entries_allowed": True,
            "breakouts_allowed": True,
            "square_off_now": False,
            "guidance": "Market closed — evaluating latest session structure & readiness.",
        }
    if t < dt_time(9, 30):
        return {
            "time_ist": t.strftime("%H:%M"),
            "phase": "OBSERVATION_AND_MAPPING",
            "entries_allowed": False,
            "breakouts_allowed": False,
            "square_off_now": False,
            "guidance": "09:15-09:30 IST Observation Only: NO ENTRIES ALLOWED. Map 15m ORB, PDH/PDL & CPR.",
        }
    if t < dt_time(11, 15):
        return {
            "time_ist": t.strftime("%H:%M"),
            "phase": "WINDOW_1_MORNING_PRIME",
            "entries_allowed": True,
            "breakouts_allowed": True,
            "square_off_now": False,
            "guidance": "09:30-11:15 IST Window 1 (Morning Prime): Breakouts & controlled pullbacks active.",
        }
    if t < dt_time(13, 15):
        return {
            "time_ist": t.strftime("%H:%M"),
            "phase": "MIDDAY_CHOP_BLACKOUT",
            "entries_allowed": allow_midday_pullbacks,
            "breakouts_allowed": False,
            "square_off_now": False,
            "guidance": (
                "11:15-13:15 IST Midday Chop Blackout: NO FRESH BREAKOUTS. Tier A+ pullbacks only."
                if allow_midday_pullbacks
                else "11:15-13:15 IST Midday Chop Blackout: NO FRESH ENTRIES. Manage/trail open trades."
            ),
        }
    if t < dt_time(14, 30):
        return {
            "time_ist": t.strftime("%H:%M"),
            "phase": "WINDOW_2_AFTERNOON_MOMENTUM",
            "entries_allowed": True,
            "breakouts_allowed": True,
            "square_off_now": False,
            "guidance": "13:15-14:30 IST Window 2 (Afternoon Momentum): Range breakouts & continuations active.",
        }
    if t < dt_time(15, 5):
        return {
            "time_ist": t.strftime("%H:%M"),
            "phase": "MANAGEMENT_ONLY",
            "entries_allowed": False,
            "breakouts_allowed": False,
            "square_off_now": False,
            "guidance": "14:30-15:05 IST Management Only: NO NEW ENTRIES. Tighten trailing stops.",
        }
    return {
        "time_ist": t.strftime("%H:%M"),
        "phase": "HARD_SQUARE_OFF",
        "entries_allowed": False,
        "breakouts_allowed": False,
        "square_off_now": True,
        "guidance": "15:05-15:10 IST Hard Square-Off: Exit all open MIS positions now.",
    }


def compute_session_vwap(df: pd.DataFrame) -> pd.Series:
    """Compute intraday VWAP anchored daily to each NSE trading session."""
    typical = (df["High"] + df["Low"] + df["Close"]) / 3.0
    pv = typical * df["Volume"]
    dates = df.index.date
    cum_pv = pv.groupby(dates).cumsum()
    cum_vol = df["Volume"].groupby(dates).cumsum().replace(0, np.nan)
    return cum_pv / cum_vol


def compute_vwap_bands(df: pd.DataFrame, vwap: pd.Series) -> pd.Series:
    """Compute volume-weighted intraday standard deviation around session VWAP."""
    typical = (df["High"] + df["Low"] + df["Close"]) / 3.0
    dates = df.index.date
    vol = df["Volume"]
    cum_vol = vol.groupby(dates).cumsum().replace(0, np.nan)
    sq_diff_vol = ((typical - vwap) ** 2) * vol
    var = sq_diff_vol.groupby(dates).cumsum() / cum_vol
    return np.sqrt(var.clip(lower=0.0))


def compute_daily_cpr_and_pivots(prev_high: float, prev_low: float, prev_close: float) -> dict[str, float]:
    """Compute standard floor Pivot, Top/Bottom CPR, Width %, and R1/R2/S1/S2."""
    pivot = (prev_high + prev_low + prev_close) / 3.0
    bc = (prev_high + prev_low) / 2.0
    tc = 2.0 * pivot - bc
    cpr_low, cpr_high = min(bc, tc), max(bc, tc)
    width_pct = ((cpr_high - cpr_low) / pivot * 100.0) if pivot > 0 else 0.0
    r1 = 2.0 * pivot - prev_low
    s1 = 2.0 * pivot - prev_high
    r2 = pivot + (prev_high - prev_low)
    s2 = pivot - (prev_high - prev_low)
    return {
        "pivot": round(pivot, 2),
        "cpr_low": round(cpr_low, 2),
        "cpr_high": round(cpr_high, 2),
        "cpr_width_pct": round(width_pct, 3),
        "r1": round(r1, 2),
        "r2": round(r2, 2),
        "s1": round(s1, 2),
        "s2": round(s2, 2),
    }


def compute_developing_poc(day_df: pd.DataFrame, bins: int = 24) -> float:
    """Compute developing intraday Point of Control (price bin with highest session volume)."""
    if day_df.empty:
        return 0.0
    lo = float(day_df["Low"].min())
    hi = float(day_df["High"].max())
    if hi <= lo:
        return float(day_df["Close"].iloc[-1])
    typical = ((day_df["High"] + day_df["Low"] + day_df["Close"]) / 3.0).to_numpy()
    vols = day_df["Volume"].to_numpy()
    hist, edges = np.histogram(typical, bins=bins, range=(lo, hi), weights=vols)
    max_idx = int(np.argmax(hist))
    return float((edges[max_idx] + edges[max_idx + 1]) / 2.0)


def compute_supertrend_series(df: pd.DataFrame, period: int = 10, multiplier: float = 2.5) -> tuple[pd.Series, pd.Series]:
    """Compute Supertrend level and direction (+1 bull / -1 bear)."""
    hl2 = (df["High"] + df["Low"]) / 2.0
    prev_c = df["Close"].shift(1)
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - prev_c).abs(), (df["Low"] - prev_c).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1.0 / period, adjust=False, min_periods=min(period, len(df))).mean().fillna(0.0)
    upper_basic = hl2 + multiplier * atr
    lower_basic = hl2 - multiplier * atr

    st = pd.Series(index=df.index, dtype=float)
    direction = pd.Series(index=df.index, dtype=int)
    closes = df["Close"].to_numpy()
    ub = upper_basic.to_numpy()
    lb = lower_basic.to_numpy()

    for i in range(len(df)):
        if i == 0:
            st.iloc[i] = lb[i]
            direction.iloc[i] = 1
            continue
        prev_st = float(st.iloc[i - 1])
        if closes[i] > prev_st:
            st.iloc[i] = max(float(lb[i]), prev_st) if direction.iloc[i - 1] == 1 else float(lb[i])
            direction.iloc[i] = 1
        else:
            st.iloc[i] = min(float(ub[i]), prev_st) if direction.iloc[i - 1] == -1 else float(ub[i])
            direction.iloc[i] = -1
    return st, direction


def calculate_nse_mis_charges(
    entry_price: float,
    exit_price: float,
    qty: int,
    bias: str = "LONG",
    flat_brokerage: float = 0.0,
) -> float:
    """Compute realistic round-trip NSE MIS charges (brokerage, STT, exch, SEBI, stamp, GST)."""
    if qty <= 0 or entry_price <= 0 or exit_price <= 0:
        return 0.0
    entry_tv = entry_price * qty
    exit_tv = exit_price * qty
    total_tv = entry_tv + exit_tv
    buy_tv = entry_tv if bias == "LONG" else exit_tv
    sell_tv = exit_tv if bias == "LONG" else entry_tv
    if flat_brokerage > 0:
        brok = 2.0 * flat_brokerage
    else:
        brok = min(20.0, 0.0003 * entry_tv) + min(20.0, 0.0003 * exit_tv)
    stt = 0.00025 * sell_tv
    exch = 0.0000297 * total_tv
    sebi = 0.000001 * total_tv
    stamp = 0.00003 * buy_tv
    gst = 0.18 * (brok + exch + sebi)
    return round(brok + stt + exch + sebi + stamp + gst, 2)


def _avoid_round_number_sl(sl_price: float, bias: str, step: float = 50.0) -> float:
    """Nudge stop-loss slightly past obvious round numbers (e.g., 800, 1000) to avoid stop sweeps."""
    if sl_price <= 0:
        return sl_price
    if sl_price >= 2000:
        step = 100.0
    elif sl_price < 200:
        step = 10.0
    nearest = round(sl_price / step) * step
    dist_pct = abs(sl_price - nearest) / max(sl_price, 1e-6)
    if dist_pct <= 0.002:
        buffer = max(0.5, sl_price * 0.0015)
        return round(nearest - buffer if bias == "LONG" else nearest + buffer, 2)
    return round(sl_price, 2)


def _compute_benchmark_context(df: pd.DataFrame, symbol: str = "^NSEI") -> dict[str, Any]:
    """Summarize benchmark/sector index intraday trend, VWAP bias, and pullback sequence."""
    if df is None or df.empty:
        return {"symbol": symbol, "regime": "UNKNOWN", "bias": "NEUTRAL", "day_chg_pct": 0.0, "higher_lows": False, "lower_highs": False}

    work = _to_ist(df.dropna(subset=["Open", "High", "Low", "Close"]).copy())
    has_vol = "Volume" in work.columns and bool((work["Volume"] > 0).any())
    latest_date = work.index[-1].date()
    day_df = work[work.index.date == latest_date].copy()
    if len(day_df) < 3:
        return {"symbol": symbol, "regime": "UNKNOWN", "bias": "NEUTRAL", "day_chg_pct": 0.0, "higher_lows": False, "lower_highs": False}

    prev_df = work[work.index.date < latest_date]
    ref_close = float(prev_df["Close"].iloc[-1]) if not prev_df.empty else float(day_df["Open"].iloc[0])
    day_df["ema20"] = work["Close"].ewm(span=20, adjust=False).mean().reindex(day_df.index)
    close_p = float(day_df["Close"].iloc[-1])
    ema20_p = float(day_df["ema20"].iloc[-1]) if pd.notna(day_df["ema20"].iloc[-1]) else close_p

    if has_vol:
        day_df["vwap"] = compute_session_vwap(day_df)
        vwap_p = float(day_df["vwap"].iloc[-1]) if pd.notna(day_df["vwap"].iloc[-1]) else ema20_p
    else:
        vwap_p = None
    chg = (close_p / ref_close - 1.0) * 100.0

    lows = day_df["Low"].tail(6).to_numpy()
    highs = day_df["High"].tail(6).to_numpy()
    higher_lows = len(lows) >= 4 and float(lows[-2:].min()) > float(lows[:3].min())
    lower_highs = len(highs) >= 4 and float(highs[-2:].max()) < float(highs[:3].max())

    # Recent bar returns for institutional absorption checks
    ret_tail = day_df["Close"].pct_change().tail(5).fillna(0.0).to_numpy()

    anchor_p = vwap_p if vwap_p is not None else ema20_p
    if close_p > anchor_p and close_p > ema20_p and (higher_lows or chg > 0.10):
        regime, bias = "BULLISH", "LONG"
    elif close_p < anchor_p and close_p < ema20_p and (lower_highs or chg < -0.10):
        regime, bias = "BEARISH", "SHORT"
    elif close_p > ema20_p and chg >= 0:
        regime, bias = "MILD_BULLISH", "LONG"
    elif close_p < ema20_p and chg <= 0:
        regime, bias = "MILD_BEARISH", "SHORT"
    else:
        regime, bias = "SIDEWAYS", "NEUTRAL"

    return {
        "symbol": symbol,
        "latest_bar": str(day_df.index[-1])[:19],
        "close": round(close_p, 2),
        "vwap": round(vwap_p, 2) if vwap_p is not None else None,
        "ema20": round(ema20_p, 2),
        "day_chg_pct": round(chg, 2),
        "higher_lows": higher_lows,
        "lower_highs": lower_highs,
        "regime": regime,
        "bias": bias,
        "recent_returns": ret_tail.tolist(),
    }


def _evaluate_direction(
    bias: str,
    day_df: pd.DataFrame,
    clean: pd.DataFrame,
    daily_df: pd.DataFrame | None,
    nifty_ctx: dict[str, Any],
    sector_ctx: dict[str, Any],
    allow_breakouts: bool = True,
    session_phase: str = "WINDOW_1_MORNING_PRIME",
) -> dict[str, Any]:
    """Compute exact 100-point 8-Layer Confluence Score, Hard Vetoes, Entry & Smart Exit for one bias."""
    is_long = bias == "LONG"
    last = day_df.iloc[-1]
    prev = day_df.iloc[-2]
    ltp = float(last["Close"])
    open_bar = float(last["Open"])
    high_bar = float(last["High"])
    low_bar = float(last["Low"])
    vwap = float(last["vwap"]) if pd.notna(last["vwap"]) else ltp
    vwap_sd = float(last["vwap_sd"]) if pd.notna(last["vwap_sd"]) and last["vwap_sd"] > 0 else max(ltp * 0.002, 0.25)
    ema9 = float(last["ema9"])
    ema20 = float(last["ema20"])
    ema50 = float(last["ema50"])
    atr = float(last["atr"]) if pd.notna(last["atr"]) and last["atr"] > 0 else max(ltp * 0.004, 0.5)
    rsi = float(last["rsi"]) if pd.notna(last["rsi"]) else 50.0
    prev_rsi = float(prev["rsi"]) if pd.notna(prev["rsi"]) else rsi
    adx = float(last["adx"]) if pd.notna(last["adx"]) else 18.0
    prev_adx = float(prev["adx"]) if pd.notna(prev["adx"]) else adx
    pdi = float(last["pdi"]) if pd.notna(last["pdi"]) else 20.0
    ndi = float(last["ndi"]) if pd.notna(last["ndi"]) else 20.0
    macd_hist = float(last["macd_hist"]) if pd.notna(last["macd_hist"]) else 0.0
    prev_macd_hist = float(prev["macd_hist"]) if pd.notna(prev["macd_hist"]) else 0.0
    avg_vol = float(last["vol_sma20"]) if pd.notna(last["vol_sma20"]) and last["vol_sma20"] > 0 else float(clean["Volume"].mean() or 1.0)
    rvol = float(last["Volume"]) / max(avg_vol, 1.0)
    prev_rvol = float(prev["Volume"]) / max(avg_vol, 1.0)
    obv_rising = len(day_df) >= 4 and float(last["obv"]) > float(day_df["obv"].iloc[-4])
    obv_falling = len(day_df) >= 4 and float(last["obv"]) < float(day_df["obv"].iloc[-4])

    # 15m MTF alignment (resampled from clean 5m or clean itself if already 15m)
    df_15m = clean.resample("15min", origin="start_day", offset="9h15min").agg(
        {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}
    ).dropna()
    mtf_15_ok = False
    if len(df_15m) >= 5:
        ema20_15 = float(df_15m["Close"].ewm(span=min(20, len(df_15m)), adjust=False).mean().iloc[-1])
        c15 = float(df_15m["Close"].iloc[-1])
        mtf_15_ok = (c15 > ema20_15 and c15 > vwap) if is_long else (c15 < ema20_15 and c15 < vwap)

    # Opening range, Day High/Low, PDH/PDL, Daily ATR & CPR
    orb_slice = day_df.between_time("09:15", "09:29")
    if orb_slice.empty:
        orb_slice = day_df.iloc[:3] if len(day_df) >= 3 else day_df.iloc[:1]
    orb_high = float(orb_slice["High"].max())
    orb_low = float(orb_slice["Low"].min())
    day_high = float(day_df["High"].max())
    day_low = float(day_df["Low"].min())
    sess_open = float(day_df["Open"].iloc[0])

    pdh = pdl = pdc = daily_atr = None
    cpr = {"pivot": ltp, "cpr_low": ltp, "cpr_high": ltp, "cpr_width_pct": 0.35, "r1": ltp * 1.01, "r2": ltp * 1.02, "s1": ltp * 0.99, "s2": ltp * 0.98}
    if daily_df is not None and len(daily_df) >= 2:
        prev_days = daily_df[daily_df.index.date < day_df.index[-1].date()]
        if not prev_days.empty:
            pdh = float(prev_days["High"].iloc[-1])
            pdl = float(prev_days["Low"].iloc[-1])
            pdc = float(prev_days["Close"].iloc[-1])
            cpr = compute_daily_cpr_and_pivots(pdh, pdl, pdc)
            d_atr_s = compute_atr(prev_days, period=min(14, max(3, len(prev_days))))
            if pd.notna(d_atr_s.iloc[-1]) and float(d_atr_s.iloc[-1]) > 0:
                daily_atr = float(d_atr_s.iloc[-1])

    if daily_atr is None:
        prev_5 = clean[clean.index.date < day_df.index[-1].date()]
        if not prev_5.empty:
            d_agg = prev_5.groupby(prev_5.index.date).agg({"High": "max", "Low": "min", "Close": "last"})
            pdh = pdh or float(d_agg["High"].iloc[-1])
            pdl = pdl or float(d_agg["Low"].iloc[-1])
            pdc = pdc or float(d_agg["Close"].iloc[-1])
            cpr = compute_daily_cpr_and_pivots(pdh, pdl, pdc)
            d_ranges = (d_agg["High"] - d_agg["Low"]).tail(14)
            daily_atr = float(d_ranges.mean()) if not d_ranges.empty else atr * 6.0
        else:
            daily_atr = atr * 6.0

    ref_close = pdc if pdc else sess_open
    stock_day_chg = (ltp / ref_close - 1.0) * 100.0
    nifty_day_chg = float(nifty_ctx.get("day_chg_pct", 0.0))
    rs_vs_nifty = (stock_day_chg - nifty_day_chg) if is_long else (nifty_day_chg - stock_day_chg)

    vetoes: list[str] = []
    notes: list[str] = []

    # ------------------------------------------------------------------
    # LAYER 1: Top-Down Macro & Sector Alignment (15 pts)
    # ------------------------------------------------------------------
    l1 = 0.0
    n_bias = nifty_ctx.get("bias", "NEUTRAL")
    if (is_long and n_bias == "LONG") or (not is_long and n_bias == "SHORT"):
        l1 += 6.0 if nifty_ctx.get("regime") in ("BULLISH", "BEARISH") else 4.0
    elif n_bias == "NEUTRAL":
        l1 += 2.0

    s_bias = sector_ctx.get("bias", "NEUTRAL")
    if sector_ctx.get("symbol") == "^NSEI":
        l1 += 2.0 if ((is_long and n_bias == "LONG") or (not is_long and n_bias == "SHORT")) else 1.0
    elif (is_long and s_bias == "LONG") or (not is_long and s_bias == "SHORT"):
        l1 += 4.0
    elif s_bias == "NEUTRAL":
        l1 += 1.5

    if mtf_15_ok:
        l1 += 5.0
    l1 = min(15.0, l1)

    # ------------------------------------------------------------------
    # LAYER 2: Cross-Sectional Relative Strength & Absorption (15 pts)
    # ------------------------------------------------------------------
    l2 = 0.0
    if rs_vs_nifty >= 1.0:
        l2 += 8.0
    elif rs_vs_nifty >= 0.4:
        l2 += 6.0
    elif rs_vs_nifty >= 0.15:
        l2 += 3.0

    # Institutional absorption: when Nifty dips (or bounces for short), stock holds/outperforms
    st_rets = day_df["Close"].pct_change().tail(5).fillna(0.0).to_numpy()
    n_rets = np.array(nifty_ctx.get("recent_returns") or [0.0] * len(st_rets))
    absorption_hits = 0
    for sr, nr in zip(st_rets[-len(n_rets):], n_rets[-len(st_rets):]):
        if is_long and nr < -0.0003 and sr >= nr * 0.5:
            absorption_hits += 1
        elif not is_long and nr > 0.0003 and sr <= nr * 0.5:
            absorption_hits += 1
    if absorption_hits >= 2:
        l2 += 7.0
    elif absorption_hits == 1 or rs_vs_nifty > 0.5:
        l2 += 4.0
    l2 = min(15.0, l2)

    # ------------------------------------------------------------------
    # LAYER 3: Market Structure, Key Levels, CPR & R:R Runway (15 pts)
    # ------------------------------------------------------------------
    l3 = 0.0
    key_break = False
    if is_long:
        key_break = (ltp > orb_high) or (pdh is not None and ltp > pdh) or (pdc is not None and ltp > pdc and ltp > vwap)
    else:
        key_break = (ltp < orb_low) or (pdl is not None and ltp < pdl) or (pdc is not None and ltp < pdc and ltp < vwap)
    if key_break:
        l3 += 5.0

    cpr_w = cpr["cpr_width_pct"]
    if cpr_w < 0.30:
        l3 += 4.0
        notes.append(f"Narrow CPR ({cpr_w:.2f}%) favors trend day")
    elif cpr_w <= 0.60:
        l3 += 2.0
    else:
        notes.append(f"Wide CPR ({cpr_w:.2f}%) — chop risk")

    # 5m Break of Structure (BOS) + 1:2 R:R space before next R1/S1/PDH/PDL barrier
    sw_win = day_df.iloc[-12:-1] if len(day_df) >= 6 else day_df.iloc[:-1]
    bos_ok = False
    if not sw_win.empty:
        bos_ok = (ltp > float(sw_win["High"].max())) if is_long else (ltp < float(sw_win["Low"].min()))
    if bos_ok or (is_long and ltp > orb_high) or (not is_long and ltp < orb_low):
        l3 += 3.0

    # Consistent entry, SL & R:R runway check
    entry = round(high_bar * 1.0005, 2) if is_long else round(low_bar * 0.9995, 2)
    pb_slice = day_df.tail(3)
    raw_sl = (float(pb_slice["Low"].min()) - 0.25 * atr) if is_long else (float(pb_slice["High"].max()) + 0.25 * atr)
    sl_px = _avoid_round_number_sl(min(raw_sl, entry - 0.8 * atr) if is_long else max(raw_sl, entry + 0.8 * atr), bias)
    risk = max(abs(entry - sl_px), 0.1)
    if is_long:
        barriers = [b for b in [cpr["r1"], cpr["r2"], pdh] if b is not None and b > entry * 1.001]
        nearest_barrier = min(barriers) if barriers else entry + 3.0 * risk
        runway_rr = (nearest_barrier - entry) / risk
    else:
        barriers = [b for b in [cpr["s1"], cpr["s2"], pdl] if b is not None and b < entry * 0.999]
        nearest_barrier = max(barriers) if barriers else entry - 3.0 * risk
        runway_rr = (entry - nearest_barrier) / risk

    if runway_rr >= 2.0:
        l3 += 3.0
    elif runway_rr >= 1.3:
        l3 += 1.5
    else:
        notes.append(f"Limited R:R runway ({runway_rr:.1f}R) before key barrier {nearest_barrier:.1f}")
    l3 = min(15.0, l3)

    # ------------------------------------------------------------------
    # LAYER 4: Trend Strength, ATR Exhaustion Guard & Squeeze (15 pts)
    # ------------------------------------------------------------------
    l4 = 0.0
    di_aligned = (pdi > ndi) if is_long else (ndi > pdi)
    if adx < 18.0:
        vetoes.append(f"ADX {adx:.1f} < 18 (sideways chop)")
    elif adx >= 25.0 and di_aligned:
        l4 += 8.0 if adx >= prev_adx else 6.5
    elif adx >= 20.0 and di_aligned:
        l4 += 6.0 if adx >= prev_adx else 4.5
    elif di_aligned:
        l4 += 2.5

    exhaustion_ratio = (day_high - day_low) / max(daily_atr, 1e-6)
    if exhaustion_ratio > 0.65:
        vetoes.append(f"Daily ATR {exhaustion_ratio*100:.0f}% exhausted (>65% veto)")
    elif exhaustion_ratio <= 0.45:
        l4 += 4.0
    else:
        l4 += 2.0

    # BB-Keltner Squeeze Release Check
    bb_mid = clean["Close"].rolling(20, min_periods=10).mean()
    bb_std = clean["Close"].rolling(20, min_periods=10).std()
    kc_mid = clean["ema20"]
    kc_u = kc_mid + 1.5 * clean["atr"]
    kc_l = kc_mid - 1.5 * clean["atr"]
    squeeze = ((bb_mid + 2.0 * bb_std) < kc_u) & ((bb_mid - 2.0 * bb_std) > kc_l)
    recent_sq = bool(squeeze.iloc[-4:-1].any()) if len(squeeze) >= 4 else False
    if recent_sq and not bool(squeeze.iloc[-1]):
        l4 += 3.0
        notes.append("BB-KC Squeeze release")
    l4 = min(15.0, l4)

    # ------------------------------------------------------------------
    # LAYER 5: Institutional Value & Mean-Reversion Guard (10 pts)
    # ------------------------------------------------------------------
    l5 = 0.0
    z_vwap = (ltp - vwap) / max(vwap_sd, 1e-6)
    dpoc = compute_developing_poc(day_df)
    if is_long:
        if z_vwap > 2.0:
            vetoes.append(f"Stretched +2σ VWAP (z={z_vwap:.2f})")
        elif 0.0 <= z_vwap <= 1.0:
            l5 += 6.0
        elif 1.0 < z_vwap <= 2.0:
            l5 += 4.0
        elif -0.35 <= z_vwap < 0.0:
            l5 += 2.5
        if ltp >= dpoc:
            l5 += 4.0
    else:
        if z_vwap < -2.0:
            vetoes.append(f"Stretched -2σ VWAP (z={z_vwap:.2f})")
        elif -1.0 <= z_vwap <= 0.0:
            l5 += 6.0
        elif -2.0 <= z_vwap < -1.0:
            l5 += 4.0
        elif 0.0 < z_vwap <= 0.35:
            l5 += 2.5
        if ltp <= dpoc:
            l5 += 4.0
    l5 = min(10.0, l5)

    # ------------------------------------------------------------------
    # LAYER 6: Pullback Execution & Volume Dynamics (10 pts)
    # ------------------------------------------------------------------
    l6 = 0.0
    ribbon_ok = (ema9 > ema20 > ema50) if is_long else (ema9 < ema20 < ema50)
    if ribbon_ok:
        l6 += 4.0
    elif (is_long and ema9 > ema20) or (not is_long and ema9 < ema20):
        l6 += 2.0

    # Controlled retest of 9 EMA / VWAP / ORB with contracting prior bar volume + expansion RVOL >= 1.5
    near_retest = (
        abs(low_bar - ema9) / ltp <= 0.004
        or abs(low_bar - vwap) / ltp <= 0.004
        or abs(float(prev["Low"]) - ema9) / ltp <= 0.004
        or abs(float(prev["Low"]) - vwap) / ltp <= 0.004
    ) if is_long else (
        abs(high_bar - ema9) / ltp <= 0.004
        or abs(high_bar - vwap) / ltp <= 0.004
        or abs(float(prev["High"]) - ema9) / ltp <= 0.004
        or abs(float(prev["High"]) - vwap) / ltp <= 0.004
    )
    vol_contract_then_expand = (prev_rvol < rvol) and (rvol >= 1.5)
    if near_retest and vol_contract_then_expand:
        l6 += 6.0
    elif rvol >= 1.5:
        l6 += 4.0
    elif rvol >= 1.2:
        l6 += 2.0
    l6 = min(10.0, l6)

    # ------------------------------------------------------------------
    # LAYER 7: Momentum & Overheat Check (10 pts)
    # ------------------------------------------------------------------
    l7 = 0.0
    if is_long:
        if rsi > 75.0:
            vetoes.append(f"5m RSI {rsi:.1f} > 75 overbought")
        elif 45.0 <= rsi <= 60.0 and rsi >= prev_rsi:
            l7 += 10.0
        elif 45.0 <= rsi <= 68.0:
            l7 += 7.5
        elif 68.0 < rsi <= 75.0:
            l7 += 4.5
        elif rsi >= 40.0 and rsi > prev_rsi:
            l7 += 4.0
    else:
        if rsi < 25.0:
            vetoes.append(f"5m RSI {rsi:.1f} < 25 oversold")
        elif 40.0 <= rsi <= 55.0 and rsi <= prev_rsi:
            l7 += 10.0
        elif 32.0 <= rsi <= 55.0:
            l7 += 7.5
        elif 25.0 <= rsi < 32.0:
            l7 += 4.5
        elif rsi <= 60.0 and rsi < prev_rsi:
            l7 += 4.0
    l7 = min(10.0, l7)

    # ------------------------------------------------------------------
    # LAYER 8: Precision Entry Trigger Signal (10 pts | >= 2 of 4 required)
    # ------------------------------------------------------------------
    bar_rng = max(high_bar - low_bar, 1e-6)
    clv = ((ltp - low_bar) - (high_bar - ltp)) / bar_rng  # [-1, +1]
    body_pct = abs(ltp - open_bar) / bar_rng

    c_clv = (clv >= 0.50 and ltp > open_bar) if is_long else (clv <= -0.50 and ltp < open_bar)
    c_expand = (body_pct >= 0.55) and (rvol >= 1.5) and ((ltp > open_bar) if is_long else (ltp < open_bar))

    pats = detect_candlestick_patterns(day_df, lookback=2, require_volume=False)
    dir_pat = next((p["pattern"] for p in reversed(pats) if p["bias"] == bias), None)
    c_retest = near_retest and ((ltp > ema9 and ltp > vwap) if is_long else (ltp < ema9 and ltp < vwap))
    c_retest_or_pat = c_retest or (dir_pat is not None)

    c_macd_obv = (
        (macd_hist > 0 and macd_hist >= prev_macd_hist and obv_rising)
        if is_long
        else (macd_hist < 0 and macd_hist <= prev_macd_hist and obv_falling)
    )

    precision_hits: list[str] = []
    if c_clv:
        precision_hits.append(f"CLV({clv:+.2f})")
    if c_expand:
        precision_hits.append(f"Expand({body_pct*100:.0f}%+{rvol:.1f}x)")
    if c_retest_or_pat:
        precision_hits.append(dir_pat if dir_pat else "VWAP/EMA9_Retest")
    if c_macd_obv:
        precision_hits.append("MACD_Hist+OBV")

    precision_count = len(precision_hits)
    l8 = min(10.0, precision_count * 3.0 + (1.0 if precision_count >= 3 else 0.0))

    if precision_count < 2:
        vetoes.append(f"Precision Entry < 2/4 triggers ({precision_count}/4)")
    if not allow_breakouts and not c_retest:
        if session_phase == "MIDDAY_CHOP_BLACKOUT":
            vetoes.append("Midday Chop Blackout: breakouts blocked")
        else:
            vetoes.append(f"Clock Gate ({session_phase}): no new entries")

    # Apply Wide CPR chop penalty only when relying on breakout without strong retest
    total_score = l1 + l2 + l3 + l4 + l5 + l6 + l7 + l8
    if cpr_w > 0.60 and not c_retest:
        total_score = max(0.0, total_score - 5.0)

    total_score = round(min(100.0, total_score), 1)
    tier = "Tier A+" if total_score >= 90.0 else ("Tier A" if total_score >= 80.0 else "WAIT/REJECT")

    # Entry, SL, Smart Target & Early Exhaustion Exit Plan (already anchored to `entry`)
    t1_rr = 1.5
    t2_rr = 2.5
    t1 = round(entry + t1_rr * risk, 2) if is_long else round(entry - t1_rr * risk, 2)
    t2 = round(entry + t2_rr * risk, 2) if is_long else round(entry - t2_rr * risk, 2)
    be_trigger = round(entry + 1.0 * risk, 2) if is_long else round(entry - 1.0 * risk, 2)
    st_val = round(float(last["supertrend"]), 2) if pd.notna(last.get("supertrend")) else round(ema9, 2)

    exit_signals: list[str] = []
    if is_long:
        if rsi > 78 or z_vwap > 1.8:
            exit_signals.append("Watch exhaustion near +2σ VWAP / RSI > 78")
        if ltp < vwap or ltp < ema9:
            exit_signals.append("Price closing under VWAP/9EMA invalidates momentum")
    else:
        if rsi < 22 or z_vwap < -1.8:
            exit_signals.append("Watch short-cover bounce near -2σ VWAP / RSI < 22")
        if ltp > vwap or ltp > ema9:
            exit_signals.append("Price reclaiming VWAP/9EMA invalidates short")

    smart_exit_rule = (
        f"Lock BE at {be_trigger} (+1R) | Book 50% at T1 {t1} (+1.5R) | "
        f"Trail rest on 9-EMA ({ema9:.2f}) / Supertrend ({st_val}) | Exit early on VWAP break or 2-bar MACD contraction | Hard close 15:05-15:10 IST"
    )

    return {
        "bias": bias,
        "score": total_score,
        "tier": tier,
        "vetoed": len(vetoes) > 0,
        "vetoes": vetoes,
        "notes": notes,
        "layer_scores": {
            "L1_macro_sector_mtf": round(l1, 1),
            "L2_relative_strength": round(l2, 1),
            "L3_structure_cpr_rr": round(l3, 1),
            "L4_adx_atr_squeeze": round(l4, 1),
            "L5_vwap_dpoc": round(l5, 1),
            "L6_ribbon_retest_vol": round(l6, 1),
            "L7_rsi_momentum": round(l7, 1),
            "L8_precision_trigger": round(l8, 1),
        },
        "precision_triggers": precision_hits,
        "entry": entry,
        "stop_loss": sl_px,
        "be_trigger_1r": be_trigger,
        "target_1": t1,
        "target_2": t2,
        "rr_runway": round(runway_rr, 2),
        "rs_vs_nifty": round(rs_vs_nifty, 2),
        "cpr_width_pct": cpr["cpr_width_pct"],
        "daily_atr": round(daily_atr, 2),
        "atr_exhaustion_pct": round(exhaustion_ratio * 100.0, 1),
        "z_vwap": round(z_vwap, 2),
        "dpoc": round(dpoc, 2),
        "clv": round(clv, 2),
        "adx": round(adx, 1),
        "rsi": round(rsi, 1),
        "rvol": round(rvol, 2),
        "orb_high": round(orb_high, 2),
        "orb_low": round(orb_low, 2),
        "pdh": round(pdh, 2) if pdh else None,
        "pdl": round(pdl, 2) if pdl else None,
        "vwap": round(vwap, 2),
        "ema9": round(ema9, 2),
        "ema20": round(ema20, 2),
        "ema50": round(ema50, 2),
        "supertrend": st_val,
        "smart_exit_rule": smart_exit_rule,
        "exit_warnings": exit_signals,
    }


def evaluate_intraday_df(
    ticker: str,
    df: pd.DataFrame,
    interval: str = "5m",
    capital: float = 100000.0,
    risk_pct: float = 0.75,
    min_price: float = 50.0,
    min_turnover_cr: float = 5.0,
    sector: str = "NSE Equity",
    daily_df: pd.DataFrame | None = None,
    nifty_ctx: dict[str, Any] | None = None,
    sector_ctx: dict[str, Any] | None = None,
    clock_ctx: dict[str, Any] | None = None,
    min_score: float = 80.0,
    leverage: float = 5.0,
    flat_brokerage: float = 0.0,
) -> dict[str, Any] | None:
    """Evaluate a single NSE stock through the 8-Layer 100-Point Intraday Confluence Engine."""
    if df is None or df.empty:
        return None

    clean = df.dropna(subset=["Open", "High", "Low", "Close"]).copy()
    if "Volume" not in clean.columns:
        clean["Volume"] = 0.0
    clean["Volume"] = clean["Volume"].fillna(0.0).clip(lower=0.0)
    if len(clean) < 20 or float(clean["Volume"].sum()) <= 0:
        return None

    clean = _to_ist(clean)
    if interval != "5m":
        # Keep compatibility if someone explicitly passes 15m data
        pass

    latest_date = clean.index[-1].date()
    day_df_raw = clean[clean.index.date == latest_date]
    if len(day_df_raw) < 4:
        return None

    latest_close = float(day_df_raw["Close"].iloc[-1])
    session_turnover_cr = float((day_df_raw["Close"] * day_df_raw["Volume"]).sum()) / 1e7
    if latest_close < min_price or session_turnover_cr < min_turnover_cr:
        return None

    clean["vwap"] = compute_session_vwap(clean)
    clean["vwap_sd"] = compute_vwap_bands(clean, clean["vwap"])
    clean["ema9"] = clean["Close"].ewm(span=9, adjust=False).mean()
    clean["ema20"] = clean["Close"].ewm(span=20, adjust=False).mean()
    clean["ema50"] = clean["Close"].ewm(span=50, adjust=False).mean()
    clean["rsi"] = compute_rsi(clean["Close"], period=14)
    clean["atr"] = compute_atr(clean, period=14)
    clean["adx"], clean["pdi"], clean["ndi"] = compute_adx(clean, period=14)
    _, _, clean["macd_hist"] = compute_macd(clean["Close"])
    clean["obv"] = compute_obv(clean)
    clean["vol_sma20"] = clean["Volume"].rolling(20, min_periods=5).mean()
    clean["supertrend"], clean["st_dir"] = compute_supertrend_series(clean, period=10, multiplier=2.5)

    day_df = clean[clean.index.date == latest_date]
    n_ctx = nifty_ctx or {"symbol": "^NSEI", "bias": "NEUTRAL", "regime": "UNKNOWN", "day_chg_pct": 0.0, "recent_returns": []}
    s_ctx = sector_ctx or n_ctx
    c_ctx = clock_ctx or evaluate_session_clock(check_time=day_df.index[-1].time(), ignore_clock=False)

    allow_breakouts = bool(c_ctx.get("breakouts_allowed", True))
    sess_phase = str(c_ctx.get("phase", "WINDOW_1_MORNING_PRIME"))
    long_eval = _evaluate_direction("LONG", day_df, clean, daily_df, n_ctx, s_ctx, allow_breakouts=allow_breakouts, session_phase=sess_phase)
    short_eval = _evaluate_direction("SHORT", day_df, clean, daily_df, n_ctx, s_ctx, allow_breakouts=allow_breakouts, session_phase=sess_phase)

    # Pick stronger valid (non-vetoed) direction; if both vetoed, pick higher score as rejected diagnostic
    if not long_eval["vetoed"] and short_eval["vetoed"]:
        best = long_eval
    elif not short_eval["vetoed"] and long_eval["vetoed"]:
        best = short_eval
    else:
        best = long_eval if long_eval["score"] >= short_eval["score"] else short_eval

    entries_allowed = bool(c_ctx.get("entries_allowed", True))
    qualified = (not best["vetoed"]) and (best["score"] >= min_score) and entries_allowed

    entry = best["entry"]
    sl = best["stop_loss"]
    risk_share = max(abs(entry - sl), 0.05)
    risk_qty = math.floor((capital * (risk_pct / 100.0)) / risk_share)
    max_mis_qty = math.floor((capital * leverage) / max(entry, 1.0))
    qty = max(0, min(risk_qty, max_mis_qty))

    est_charges = calculate_nse_mis_charges(entry, best["target_1"], qty, best["bias"], flat_brokerage=flat_brokerage)
    expected_1r_rs = risk_share * qty
    cost_drag_pct = round((est_charges / expected_1r_rs) * 100.0, 1) if expected_1r_rs > 0 else 100.0

    verdict = best["tier"] if qualified else "NO_TRADE"
    if not entries_allowed and not best["vetoed"] and best["score"] >= min_score:
        best["vetoes"].append(f"Clock Gate: {c_ctx.get('phase')}")

    return {
        "ticker": ticker,
        "sector": sector,
        "sector_index": s_ctx.get("symbol", "^NSEI"),
        "interval": interval,
        "latest_bar": str(day_df.index[-1])[:19],
        "session_phase": c_ctx.get("phase"),
        "ltp": round(latest_close, 2),
        "turnover_cr": round(session_turnover_cr, 2),
        "bias": best["bias"] if qualified else "NEUTRAL",
        "candidate_bias": best["bias"],
        "verdict": verdict,
        "qualified": qualified,
        "score": best["score"],
        "tier": best["tier"],
        "vetoes": best["vetoes"],
        "notes": best["notes"],
        "layer_scores": best["layer_scores"],
        "precision_triggers": best["precision_triggers"],
        "entry": entry if qualified else None,
        "stop_loss": sl if qualified else None,
        "be_trigger_1r": best["be_trigger_1r"] if qualified else None,
        "target_1": best["target_1"] if qualified else None,
        "target_2": best["target_2"] if qualified else None,
        "suggested_qty": qty if qualified else 0,
        "est_charges_rs": est_charges,
        "cost_drag_1r_pct": cost_drag_pct,
        "rs_vs_nifty": best["rs_vs_nifty"],
        "cpr_width_pct": best["cpr_width_pct"],
        "atr_exhaustion_pct": best["atr_exhaustion_pct"],
        "z_vwap": best["z_vwap"],
        "dpoc": best["dpoc"],
        "clv": best["clv"],
        "adx": best["adx"],
        "rsi": best["rsi"],
        "rvol": best["rvol"],
        "vwap": best["vwap"],
        "orb_high": best["orb_high"],
        "orb_low": best["orb_low"],
        "pdh": best["pdh"],
        "pdl": best["pdl"],
        "ema9": best["ema9"],
        "ema20": best["ema20"],
        "ema50": best["ema50"],
        "supertrend": best["supertrend"],
        "smart_exit_rule": best["smart_exit_rule"],
        "exit_warnings": best["exit_warnings"],
    }


def allocate_ranked_setups(
    results: list[dict[str, Any]],
    max_trades: int = 0,
    max_per_sector: int = 2,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Rank qualifying setups strictly by (Confluence Score, |RS|, Turnover)
    and apply flexible Sector Correlation Guard & dynamic max_trades cap.
    """
    qualifying = [r for r in results if r and r.get("qualified")]
    qualifying.sort(
        key=lambda r: (float(r["score"]), abs(float(r["rs_vs_nifty"])), float(r["turnover_cr"])),
        reverse=True,
    )

    selected: list[dict[str, Any]] = []
    sector_skipped: list[dict[str, Any]] = []
    sec_counts: dict[str, int] = {}

    for item in qualifying:
        sec = item.get("sector") or "Other"
        cnt = sec_counts.get(sec, 0)
        if max_per_sector > 0 and cnt >= max_per_sector:
            flagged = dict(item)
            flagged["sector_note"] = f"Correlation guard: skipped (> {max_per_sector} in {sec})"
            sector_skipped.append(flagged)
            continue
        sec_counts[sec] = cnt + 1
        ranked = dict(item)
        ranked["rank"] = len(selected) + 1
        selected.append(ranked)
        if max_trades > 0 and len(selected) >= max_trades:
            break

    return selected, sector_skipped


def _batch_download(
    tickers: list[str],
    interval: str = "5m",
    period: str = "5d",
    chunk_size: int = 200,
) -> dict[str, pd.DataFrame]:
    """Batch-download OHLCV dataframes concurrently via yfinance."""
    clean_tickers = list(dict.fromkeys(tickers))
    if not clean_tickers:
        return {}
    if len(clean_tickers) == 1:
        hist = yf.Ticker(clean_tickers[0]).history(period=period, interval=interval)
        return {clean_tickers[0]: hist} if hist is not None and not hist.empty else {}

    out: dict[str, pd.DataFrame] = {}
    for start in range(0, len(clean_tickers), chunk_size):
        batch = clean_tickers[start : start + chunk_size]
        raw = yf.download(
            tickers=batch,
            period=period,
            interval=interval,
            group_by="ticker",
            auto_adjust=False,
            threads=True,
            progress=False,
        )
        if raw is None or raw.empty:
            continue
        if not isinstance(raw.columns, pd.MultiIndex):
            if len(batch) == 1:
                out[batch[0]] = raw
            continue
        lvl0 = set(raw.columns.get_level_values(0))
        for tk in batch:
            if tk in lvl0:
                sub = raw[tk].dropna(how="all")
                if not sub.empty:
                    out[tk] = sub
    return out


def _print_single_intraday(res: dict[str, Any] | None, nifty_ctx: dict[str, Any], clock_ctx: dict[str, Any], live_quote: dict[str, Any] | None) -> None:
    """Print detailed single-stock 8-layer confluence audit and precision entry/exit plan."""
    print("=" * 100)
    print(f"SESSION CLOCK: {clock_ctx['time_ist']} IST | Phase: {clock_ctx['phase']} | {clock_ctx['guidance']}")
    print(f"NIFTY 50: {nifty_ctx.get('regime')} (Close: {nifty_ctx.get('close')}, Day Chg: {nifty_ctx.get('day_chg_pct', 0.0):+.2f}%, VWAP: {nifty_ctx.get('vwap')})")
    if not res:
        print("NO QUALIFYING TRADE — STAY IN CASH (Insufficient data or below liquidity threshold).")
        print("=" * 100)
        return

    live_str = f" | NSE Live: Rs {live_quote['ltp']} ({live_quote['pchange']:+.2f}%)" if live_quote else ""
    print("-" * 100)
    print(
        f"{res['ticker']} [{res['sector']}] | Bar: {res['latest_bar']} | LTP: Rs {res['ltp']}{live_str} | "
        f"Score: {res['score']}/100 ({res['tier']}) | Bias: {res['candidate_bias']}"
    )
    print(f"  Verdict: {'TAKE TRADE (' + res['tier'] + ')' if res['qualified'] else 'NO QUALIFYING TRADE — STAY IN CASH'}")
    print(
        f"  VWAP: {res['vwap']} (Z={res['z_vwap']:+.2f}, dPOC={res['dpoc']}) | 15m ORB: {res['orb_low']}-{res['orb_high']} | "
        f"PDH/PDL: {res['pdh']}/{res['pdl']} | CPR Width: {res['cpr_width_pct']}%"
    )
    print(
        f"  ADX: {res['adx']} | RSI: {res['rsi']} | RVOL: {res['rvol']}x | CLV: {res['clv']:+.2f} | "
        f"RS vs Nifty: {res['rs_vs_nifty']:+.2f}% | Daily ATR Burn: {res['atr_exhaustion_pct']}%"
    )
    print(f"  8-Layer Breakdown: {res['layer_scores']}")
    print(f"  Precision Triggers ({len(res['precision_triggers'])}/4): {', '.join(res['precision_triggers']) or 'None'}")
    if res["vetoes"]:
        print(f"  HARD VETOES / BLOCKS: {', '.join(res['vetoes'])}")
    if res["qualified"]:
        print(
            f"  >>> ENTRY: Rs {res['entry']} | SL: Rs {res['stop_loss']} | BE Lock (+1R): Rs {res['be_trigger_1r']} | "
            f"T1 (+1.5R): Rs {res['target_1']} | T2 (+2.5R): Rs {res['target_2']} | Qty: {res['suggested_qty']} (Est. Fees: Rs {res['est_charges_rs']})"
        )
        print(f"  >>> SMART EXIT: {res['smart_exit_rule']}")
    print("=" * 100)


def main() -> int:
    """CLI entrypoint for strict 8-layer Mode B intraday scan & single-stock audit."""
    parser = argparse.ArgumentParser(description="Strict 8-Layer NSE Intraday Analysis & Signal Engine")
    parser.add_argument("--ticker", type=str, help="Audit a single NSE stock (e.g., GRAPHITE or RELIANCE.NS)")
    parser.add_argument("--universe", type=str, default="nifty500", choices=["nifty50", "nifty100", "nifty200", "nifty500", "all_nse"])
    parser.add_argument("--sector", type=str, default=None, help="Filter scan to one NSE sector (e.g., Pharma, Financial, Metal)")
    parser.add_argument("--limit", type=int, default=0, help="Limit universe symbols scanned (0 = all)")
    parser.add_argument("--max-trades", "--top", dest="max_trades", type=int, default=0, help="Max ranked setups to return (0 = all >= threshold)")
    parser.add_argument("--max-per-sector", type=int, default=2, help="Sector correlation cap (0 = disabled; automatically disabled with --sector)")
    parser.add_argument("--capital", type=float, default=100000.0, help="Trading capital in INR")
    parser.add_argument("--risk-pct", type=float, default=0.75, help="Max risk %% per trade (default 0.75%%)")
    parser.add_argument("--leverage", type=float, default=5.0, help="MIS leverage multiplier (default 5.0)")
    parser.add_argument("--losses", type=int, default=0, help="Consecutive losses in current session (raises threshold to Tier A+ 90+ at >=2)")
    parser.add_argument("--flat-brokerage", type=float, default=0.0, help="Flat brokerage per order in INR (0 = 0.03%% capped at Rs 20)")
    parser.add_argument("--min-price", type=float, default=50.0, help="Minimum LTP in INR")
    parser.add_argument("--min-turnover", type=float, default=5.0, help="Minimum session turnover in Rs Cr")
    parser.add_argument("--allow-midday-pullbacks", action="store_true", help="Allow strictly gated pullbacks during 11:15-13:15 blackout")
    parser.add_argument("--eval-time", type=str, default=None, help="Override IST clock HH:MM for simulation/replay")
    parser.add_argument("--ignore-clock", action="store_true", help="Bypass IST session clock gate")
    parser.add_argument("--out", type=str, default=None, help="Export qualifying setups to .md or .csv")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args()

    check_time = datetime.strptime(args.eval_time, "%H:%M").time() if args.eval_time else None
    clock_ctx = evaluate_session_clock(check_time, allow_midday_pullbacks=args.allow_midday_pullbacks, ignore_clock=args.ignore_clock)
    min_score = 90.0 if args.losses >= 2 else 80.0
    max_per_sector = 0 if args.sector else args.max_per_sector

    # Fetch benchmark & sector index intraday feeds
    sector_tickers = list(dict.fromkeys(["^NSEI"] + list(SECTOR_INDEX_MAP.values())))
    idx_frames = _batch_download(sector_tickers, interval="5m", period="5d")
    if check_time and dt_time(9, 15) <= check_time <= dt_time(15, 30):
        for k, frame in list(idx_frames.items()):
            f_ist = _to_ist(frame)
            ld = f_ist.index[-1].date()
            idx_frames[k] = f_ist[(f_ist.index.date < ld) | (f_ist.index.time <= check_time)]
    nifty_ctx = _compute_benchmark_context(idx_frames.get("^NSEI"), "^NSEI")
    sector_ctxs = {k: _compute_benchmark_context(idx_frames.get(k), k) for k in sector_tickers}

    if args.ticker:
        sym = normalize_nse_ticker(args.ticker)
        d5 = _batch_download([sym], interval="5m", period="5d").get(sym)
        if d5 is not None and not d5.empty and check_time and dt_time(9, 15) <= check_time <= dt_time(15, 30):
            d5_ist = _to_ist(d5)
            ld = d5_ist.index[-1].date()
            d5 = d5_ist[(d5_ist.index.date < ld) | (d5_ist.index.time <= check_time)]
        d1 = _batch_download([sym], interval="1d", period="1mo").get(sym)
        live_q = fetch_nse_live_quote(sym) if not args.eval_time else None
        const_match = next((c for c in fetch_nse_constituents("nifty500") if c["ticker"] == sym), None)
        sector_name = const_match.get("industry", "NSE Equity") if const_match else "NSE Equity"
        sec_idx = map_sector_index(sector_name)
        res = evaluate_intraday_df(
            sym,
            d5,
            interval="5m",
            capital=args.capital,
            risk_pct=args.risk_pct,
            min_price=args.min_price,
            min_turnover_cr=args.min_turnover,
            sector=sector_name,
            daily_df=d1,
            nifty_ctx=nifty_ctx,
            sector_ctx=sector_ctxs.get(sec_idx, nifty_ctx),
            clock_ctx=clock_ctx,
            min_score=min_score,
            leverage=args.leverage,
            flat_brokerage=args.flat_brokerage,
        )
        if args.out and res:
            export_report(args.out, f"8-Layer Intraday Audit: {sym}", [res], [f"Clock: {clock_ctx['guidance']}"])
        if args.json:
            print(json.dumps({"clock": clock_ctx, "nifty": nifty_ctx, "live_quote": live_q, "result": res}, indent=2))
        else:
            _print_single_intraday(res, nifty_ctx, clock_ctx, live_q)
        return 0

    constituents = fetch_nse_constituents(args.universe)
    if args.sector:
        s_low = args.sector.lower().strip()
        constituents = [c for c in constituents if s_low in c.get("industry", "").lower()]
    if args.limit > 0:
        constituents = constituents[: args.limit]

    meta_by_tk = {c["ticker"]: c for c in constituents}
    tickers = list(meta_by_tk.keys())
    frames_5m = _batch_download(tickers, interval="5m", period="5d")
    if check_time and dt_time(9, 15) <= check_time <= dt_time(15, 30):
        for tk, frame in list(frames_5m.items()):
            f_ist = _to_ist(frame)
            ld = f_ist.index[-1].date()
            sliced = f_ist[(f_ist.index.date < ld) | (f_ist.index.time <= check_time)]
            if not sliced.empty:
                frames_5m[tk] = sliced
    frames_1d = _batch_download(list(frames_5m.keys()), interval="1d", period="1mo")

    evaluated: list[dict[str, Any]] = []
    for tk, df5 in frames_5m.items():
        meta = meta_by_tk[tk]
        sec_idx = map_sector_index(meta.get("industry", ""))
        res = evaluate_intraday_df(
            tk,
            df5,
            interval="5m",
            capital=args.capital,
            risk_pct=args.risk_pct,
            min_price=args.min_price,
            min_turnover_cr=args.min_turnover,
            sector=meta.get("industry", "NSE Equity"),
            daily_df=frames_1d.get(tk),
            nifty_ctx=nifty_ctx,
            sector_ctx=sector_ctxs.get(sec_idx, nifty_ctx),
            clock_ctx=clock_ctx,
            min_score=min_score,
            leverage=args.leverage,
            flat_brokerage=args.flat_brokerage,
        )
        if res:
            evaluated.append(res)

    selected, skipped = allocate_ranked_setups(evaluated, max_trades=args.max_trades, max_per_sector=max_per_sector)

    if args.out:
        out_rows = [{
            "Rank": r["rank"], "Ticker": r["ticker"], "Sector": r["sector"], "Tier": r["tier"],
            "Score": r["score"], "Bias": r["bias"], "LTP": r["ltp"], "Entry": r["entry"],
            "Stop_Loss": r["stop_loss"], "Target_1": r["target_1"], "Target_2": r["target_2"],
            "Qty": r["suggested_qty"], "Est_Fees": r["est_charges_rs"], "RS_Nifty": r["rs_vs_nifty"],
            "RVOL": r["rvol"], "Precision": "+".join(r["precision_triggers"]),
        } for r in selected]
        export_report(args.out, f"8-Layer NSE Intraday Leaderboard ({args.universe})", out_rows, [clock_ctx["guidance"]])

    if args.json:
        print(json.dumps({
            "clock": clock_ctx,
            "nifty": nifty_ctx,
            "min_score": min_score,
            "evaluated_liquid": len(evaluated),
            "qualifying_count": len(selected),
            "selected": selected,
            "sector_skipped": skipped,
        }, indent=2))
        return 0

    print(f"SESSION CLOCK: {clock_ctx['time_ist']} IST | {clock_ctx['phase']} | {clock_ctx['guidance']}")
    if args.losses >= 2:
        print(f"ADAPTIVE RISK GUARD: {args.losses} consecutive losses -> Pause 15-20m & restricted to Tier A+ (>= 90/100) ONLY.")
    print(f"NIFTY 50: {nifty_ctx.get('regime')} ({nifty_ctx.get('day_chg_pct', 0.0):+.2f}%) | Evaluated Liquid: {len(evaluated)}/{len(tickers)} | Min Score: {min_score:.0f}/100")
    print("=" * 140)

    if not selected:
        print("NO QUALIFYING TRADE — STAY IN CASH")
        top_near = sorted(evaluated, key=lambda x: x["score"], reverse=True)[:5]
        if top_near:
            print("\nTop Near-Miss Diagnostics (Vetoed / Below Threshold):")
            for m in top_near:
                print(f"  {m['ticker']:14s} | {m['candidate_bias']:5s} | Score {m['score']:5.1f}/100 | Vetoes: {', '.join(m['vetoes']) or 'Score < threshold'}")
        return 0

    print(f"{'Rank':4s} | {'Ticker':14s} | {'Tier':7s} | {'Score':5s} | {'Bias':5s} | {'LTP':8s} | {'Entry':8s} | {'SL':8s} | {'T1(1.5R)':8s} | {'Qty':4s} | {'RS%':6s} | {'Sector'}")
    print("-" * 140)
    for s in selected:
        print(
            f"{s['rank']:4d} | {s['ticker']:14s} | {s['tier']:7s} | {s['score']:5.1f} | {s['bias']:5s} | "
            f"{s['ltp']:8.2f} | {s['entry']:8.2f} | {s['stop_loss']:8.2f} | {s['target_1']:8.2f} | "
            f"{s['suggested_qty']:4d} | {s['rs_vs_nifty']:+5.2f}% | {s['sector'][:24]}"
        )
    if skipped:
        print(f"\nSector Correlation Guard skipped {len(skipped)} additional setups (> {max_per_sector} per sector).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
