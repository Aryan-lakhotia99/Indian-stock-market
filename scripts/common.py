"""Shared utilities for NSE constituent discovery, indicators, and candlesticks."""

from __future__ import annotations

import io
import os
import threading
import time
from typing import Any

import numpy as np
import pandas as pd
import requests

try:
    from curl_cffi import requests as cf_requests  # type: ignore
except Exception:
    cf_requests = None

UNIVERSE_URLS = {
    "nifty50": "https://www.niftyindices.com/IndexConstituent/ind_nifty50list.csv",
    "nifty100": "https://www.niftyindices.com/IndexConstituent/ind_nifty100list.csv",
    "nifty200": "https://www.niftyindices.com/IndexConstituent/ind_nifty200list.csv",
    "nifty500": "https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv",
}
NSE_ALL_EQUITY_URL = "https://archives.nseindia.com/content/equities/EQUITY_L.csv"

FALLBACK_LIQUID_NSE = [
    ("TCS", "Information Technology"), ("INFY", "Information Technology"),
    ("HCLTECH", "Information Technology"), ("PERSISTENT", "Information Technology"),
    ("COFORGE", "Information Technology"), ("OFSS", "Information Technology"),
    ("ECLERX", "Information Technology"), ("KPITTECH", "Information Technology"),
    ("HDFCBANK", "Financial Services"), ("ICICIBANK", "Financial Services"),
    ("SBIN", "Financial Services"), ("AXISBANK", "Financial Services"),
    ("KOTAKBANK", "Financial Services"), ("BAJFINANCE", "Financial Services"),
    ("CHOLAFIN", "Financial Services"), ("MUTHOOTFIN", "Financial Services"),
    ("HDFCAMC", "Financial Services"), ("BSE", "Financial Services"),
    ("CDSL", "Financial Services"), ("MCX", "Financial Services"),
    ("HINDUNILVR", "Fast Moving Consumer Goods"), ("ITC", "Fast Moving Consumer Goods"),
    ("NESTLEIND", "Fast Moving Consumer Goods"), ("BRITANNIA", "Fast Moving Consumer Goods"),
    ("VBL", "Fast Moving Consumer Goods"), ("MARICO", "Fast Moving Consumer Goods"),
    ("PIDILITIND", "Chemicals"), ("ASIANPAINT", "Consumer Durables"),
    ("SUNPHARMA", "Healthcare"), ("LUPIN", "Healthcare"),
    ("CIPLA", "Healthcare"), ("DRREDDY", "Healthcare"),
    ("DIVISLAB", "Healthcare"), ("ZYDUSLIFE", "Healthcare"),
    ("AJANTPHARM", "Healthcare"), ("LALPATHLAB", "Healthcare"),
    ("APOLLOHOSP", "Healthcare"), ("MAXHEALTH", "Healthcare"),
    ("MARUTI", "Automobile and Auto Components"), ("M&M", "Automobile and Auto Components"),
    ("BAJAJ-AUTO", "Automobile and Auto Components"), ("EICHERMOT", "Automobile and Auto Components"),
    ("TVSMOTOR", "Automobile and Auto Components"), ("HEROMOTOCO", "Automobile and Auto Components"),
    ("UNOMINDA", "Automobile and Auto Components"), ("LT", "Construction"),
    ("HAL", "Capital Goods"), ("BEL", "Capital Goods"),
    ("POLYCAB", "Capital Goods"), ("CUMMINSIND", "Capital Goods"),
    ("SIEMENS", "Capital Goods"), ("ABB", "Capital Goods"),
    ("SOLARINDS", "Chemicals"), ("CGPOWER", "Capital Goods"),
    ("KEI", "Capital Goods"), ("TRITURBINE", "Capital Goods"),
    ("TITAN", "Consumer Durables"), ("TRENT", "Consumer Services"),
    ("DIXON", "Consumer Durables"), ("DMART", "Consumer Services"),
    ("RELIANCE", "Oil Gas & Consumable Fuels"), ("BHARTIARTL", "Telecommunication"),
    ("NTPC", "Power"), ("POWERGRID", "Power"),
]


def normalize_nse_ticker(symbol: str) -> str:
    """Normalize an Indian equity ticker to Yahoo Finance `.NS` format."""
    cleaned = symbol.strip().upper()
    if cleaned.startswith("^") or cleaned.endswith((".NS", ".BO")):
        return cleaned
    return f"{cleaned}.NS"


def fetch_nse_constituents(universe: str = "nifty200", timeout: int = 12) -> list[dict[str, str]]:
    """Fetch NSE constituents dynamically (`nifty50`..`nifty500` or `all_nse` EQ series)."""
    key = universe.lower().strip()
    if key == "all_nse":
        try:
            resp = requests.get(NSE_ALL_EQUITY_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=timeout)
            resp.raise_for_status()
            df = pd.read_csv(io.StringIO(resp.text))
            df.columns = [str(c).strip() for c in df.columns]
            if {"SYMBOL", "SERIES"}.issubset(df.columns):
                eq_df = df[df["SERIES"].astype(str).str.strip() == "EQ"]
                rows = []
                for _, row in eq_df.iterrows():
                    sym = str(row["SYMBOL"]).strip()
                    if not sym or sym == "nan":
                        continue
                    rows.append({
                        "ticker": normalize_nse_ticker(sym),
                        "symbol": sym,
                        "name": str(row.get("NAME OF COMPANY", sym)).strip(),
                        "industry": "NSE Equity",
                    })
                if rows:
                    return rows
        except Exception:
            pass

    url = UNIVERSE_URLS.get(key)
    if url:
        try:
            resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=timeout)
            resp.raise_for_status()
            df = pd.read_csv(io.StringIO(resp.text))
            if {"Symbol", "Industry"}.issubset(df.columns):
                rows = []
                for _, row in df.iterrows():
                    sym = str(row["Symbol"]).strip()
                    if not sym or sym == "nan":
                        continue
                    rows.append({
                        "ticker": normalize_nse_ticker(sym),
                        "symbol": sym,
                        "name": str(row.get("Company Name", sym)).strip(),
                        "industry": str(row.get("Industry", "Other")).strip(),
                    })
                if rows:
                    return rows
        except Exception:
            pass

    return [
        {"ticker": normalize_nse_ticker(sym), "symbol": sym, "name": sym, "industry": ind}
        for sym, ind in FALLBACK_LIQUID_NSE
    ]


def safe_cagr(values: list[float] | pd.Series) -> float | None:
    """Compute CAGR (%) from an oldest-to-newest numeric sequence."""
    clean = [float(v) for v in values if pd.notna(v)]
    if len(clean) < 2:
        return None
    start, end = clean[0], clean[-1]
    periods = len(clean) - 1
    if start <= 0 or end <= 0:
        return None
    return ((end / start) ** (1.0 / periods) - 1.0) * 100.0


def compute_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """Compute Wilder/SMA-smoothed RSI(14) without external TA dependencies."""
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    rs = gain / loss.replace(0, np.nan)
    return 100.0 - (100.0 / (1.0 + rs))


def compute_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Compute Wilder-smoothed Average True Range (ATR) on OHLC dataframe."""
    prev_close = df["Close"].shift(1)
    tr = pd.concat([
        df["High"] - df["Low"],
        (df["High"] - prev_close).abs(),
        (df["Low"] - prev_close).abs(),
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1.0 / period, adjust=False, min_periods=min(period, len(df))).mean()


def compute_yang_zhang_vol(df: pd.DataFrame, window: int = 21) -> pd.Series:
    """Compute annualized Yang-Zhang (2000) drift-independent OHLC volatility."""
    if df is None or len(df) < 3:
        return pd.Series(dtype=float)
    o = df["Open"].astype(float).replace(0, np.nan)
    h = df["High"].astype(float).replace(0, np.nan)
    l = df["Low"].astype(float).replace(0, np.nan)
    c = df["Close"].astype(float).replace(0, np.nan)
    prev_c = c.shift(1)

    log_ho = np.log(h / o)
    log_lo = np.log(l / o)
    log_co = np.log(c / o)
    log_oc = np.log(o / prev_c)
    log_hc = np.log(h / c)
    log_lc = np.log(l / c)

    rs = log_ho * log_hc + log_lo * log_lc
    n = max(2, int(window))
    k = 0.34 / (1.34 + (n + 1.0) / (n - 1.0))

    var_o = log_oc.rolling(n, min_periods=min(10, n)).var(ddof=1)
    var_c = log_co.rolling(n, min_periods=min(10, n)).var(ddof=1)
    var_rs = rs.rolling(n, min_periods=min(10, n)).mean()

    yz_var = (var_o + k * var_c + (1.0 - k) * var_rs).clip(lower=0.0)
    return np.sqrt(yz_var * 252.0)


def _candle_parts(df: pd.DataFrame) -> pd.DataFrame:
    """Attach standard candle anatomy columns (body, wicks, range, direction)."""
    out = df.copy()
    out["body"] = (out["Close"] - out["Open"]).abs()
    out["range"] = (out["High"] - out["Low"]).clip(lower=1e-6)
    out["upper_wick"] = out["High"] - out[["Open", "Close"]].max(axis=1)
    out["lower_wick"] = out[["Open", "Close"]].min(axis=1) - out["Low"]
    out["is_green"] = out["Close"] > out["Open"]
    out["is_red"] = out["Close"] < out["Open"]
    out["vol_sma20"] = out["Volume"].rolling(20, min_periods=5).mean()
    return out


def _trend_is_down(df: pd.DataFrame, idx: int, window: int = 5) -> bool:
    """Check if recent closes prior to `idx` were trending lower."""
    start = max(0, idx - window)
    if idx - start < 2:
        return False
    return float(df["Close"].iloc[idx - 1]) < float(df["Close"].iloc[start:idx].mean())


def _trend_is_up(df: pd.DataFrame, idx: int, window: int = 5) -> bool:
    """Check if recent closes prior to `idx` were trending higher."""
    start = max(0, idx - window)
    if idx - start < 2:
        return False
    return float(df["Close"].iloc[idx - 1]) > float(df["Close"].iloc[start:idx].mean())


def _is_doji(row: pd.Series) -> bool:
    """True if candle body is <= 12% of total range."""
    return float(row["body"]) <= 0.12 * float(row["range"])


def detect_candlestick_patterns(
    df: pd.DataFrame,
    lookback: int = 4,
    require_volume: bool = False,
    min_vol_ratio: float = 1.2,
) -> list[dict[str, Any]]:
    """Detect bullish and bearish candlestick patterns across the last `lookback` bars."""
    if df is None or len(df) < 6:
        return []

    work = _candle_parts(df)
    start_idx = max(2, len(work) - lookback)
    hits: list[dict[str, Any]] = []

    for i in range(start_idx, len(work)):
        c0 = work.iloc[i]
        c1 = work.iloc[i - 1]
        c2 = work.iloc[i - 2]

        avg_vol = float(c0["vol_sma20"]) if pd.notna(c0["vol_sma20"]) and c0["vol_sma20"] > 0 else float(work["Volume"].mean() or 1.0)
        vol_ratio = float(c0["Volume"]) / max(avg_vol, 1.0)
        if require_volume and vol_ratio < min_vol_ratio:
            continue

        ts = str(work.index[i])[:19]
        b0, b1, b2 = float(c0["body"]), float(c1["body"]), float(c2["body"])
        r0, r1, r2 = float(c0["range"]), float(c1["range"]), float(c2["range"])
        uw0, lw0 = float(c0["upper_wick"]), float(c0["lower_wick"])

        found: list[tuple[str, str]] = []

        # --- Bullish Patterns ---
        if c1["is_red"] and c0["is_green"] and c0["Close"] >= c1["Open"] and c0["Open"] <= c1["Close"] and b0 >= 2.0 * max(b1, 1e-6):
            found.append(("Bullish Engulfing", "LONG"))
        if c0["is_green"] and b0 >= 0.75 * r0 and uw0 <= 0.15 * r0:
            found.append(("Bullish Marubozu", "LONG"))
        if b0 > 0 and lw0 >= 2.0 * b0 and uw0 <= 0.4 * b0 and _trend_is_down(work, i):
            found.append(("Hammer", "LONG"))
        if b0 > 0 and uw0 >= 2.0 * b0 and lw0 <= 0.4 * b0 and _trend_is_down(work, i):
            found.append(("Inverted Hammer", "LONG"))
        if _is_doji(c0) and lw0 >= 0.6 * r0 and uw0 <= 0.15 * r0 and _trend_is_down(work, i):
            found.append(("Dragonfly Doji", "LONG"))
        if c2["is_red"] and b2 >= 0.4 * r2 and b1 <= 0.35 * b2 and c0["is_green"] and c0["Close"] > (c2["Open"] + c2["Close"]) / 2.0:
            if c1["High"] < min(c2["Low"], c0["Low"]):
                found.append(("Bullish Abandoned Baby", "LONG"))
            else:
                found.append(("Morning Star", "LONG"))
        if c2["is_green"] and c1["is_green"] and c0["is_green"] and b2 > 0.45 * r2 and b1 > 0.45 * r1 and b0 > 0.45 * r0:
            if c0["Close"] > c1["Close"] > c2["Close"] and c1["Open"] >= c2["Open"] and c0["Open"] >= c1["Open"]:
                found.append(("Three White Soldiers", "LONG"))

        # --- Bearish Patterns ---
        if c1["is_green"] and c0["is_red"] and c0["Open"] >= c1["Close"] and c0["Close"] <= c1["Open"] and b0 >= 1.5 * max(b1, 1e-6):
            found.append(("Bearish Engulfing", "SHORT"))
        if c0["is_red"] and b0 >= 0.75 * r0 and lw0 <= 0.15 * r0:
            found.append(("Bearish Marubozu", "SHORT"))
        if b0 > 0 and uw0 >= 2.0 * b0 and lw0 <= 0.4 * b0 and _trend_is_up(work, i):
            found.append(("Shooting Star", "SHORT"))
        if c2["is_green"] and b2 >= 0.4 * r2 and b1 <= 0.35 * b2 and c0["is_red"] and c0["Close"] < (c2["Open"] + c2["Close"]) / 2.0:
            if c1["Low"] > max(c2["High"], c0["High"]):
                found.append(("Bearish Abandoned Baby", "SHORT"))
            else:
                found.append(("Evening Star", "SHORT"))
        if c2["is_green"] and b2 >= 0.4 * r2 and _is_doji(c1) and c0["is_red"] and c0["Close"] < c1["Low"]:
            found.append(("Bearish Doji Star", "SHORT"))
        if c2["is_red"] and c1["is_red"] and c0["is_red"] and b2 > 0.45 * r2 and b1 > 0.45 * r1 and b0 > 0.45 * r0:
            if c0["Close"] < c1["Close"] < c2["Close"] and c1["Open"] <= c2["Open"] and c0["Open"] <= c1["Open"]:
                found.append(("Three Black Crows", "SHORT"))

        for pattern_name, bias in found:
            hits.append({
                "timestamp": ts,
                "pattern": pattern_name,
                "bias": bias,
                "vol_ratio": round(vol_ratio, 2),
                "open": round(float(c0["Open"]), 2),
                "high": round(float(c0["High"]), 2),
                "low": round(float(c0["Low"]), 2),
                "close": round(float(c0["Close"]), 2),
            })

    return hits


def export_report(
    out_path: str,
    title: str,
    rows: list[dict[str, Any]],
    notes: list[str] | None = None,
) -> str:
    """Export structured scan/audit rows to `.csv` or `.md` Markdown report."""
    parent = os.path.dirname(os.path.abspath(out_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    df = pd.DataFrame(rows)
    if out_path.lower().endswith(".csv"):
        df.to_csv(out_path, index=False)
        return out_path

    lines = [f"# {title}", ""]
    if notes:
        for note in notes:
            lines.append(f"- {note}")
        lines.append("")
    if df.empty:
        lines.append("_No qualifying rows found._")
    else:
        headers = [str(c) for c in df.columns]
        lines.append("| " + " | ".join(headers) + " |")
        lines.append("| " + " | ".join(["---"] * len(headers)) + " |")
        for _, row in df.iterrows():
            vals = [str(row[c]).replace("|", "/") if pd.notna(row[c]) else "-" for c in df.columns]
            lines.append("| " + " | ".join(vals) + " |")
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return out_path


def compute_adx(df: pd.DataFrame, period: int = 14) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Compute Wilder-smoothed ADX(14), +DI, and -DI without external TA libraries."""
    high = df["High"]
    low = df["Low"]
    prev_close = df["Close"].shift(1)

    up_move = high.diff()
    down_move = -low.diff()

    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)

    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low - prev_close).abs(),
    ], axis=1).max(axis=1)

    atr = tr.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean().replace(0, np.nan)
    plus_di = 100.0 * pd.Series(plus_dm, index=df.index).ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean() / atr
    minus_di = 100.0 * pd.Series(minus_dm, index=df.index).ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean() / atr
    dx = 100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    adx = dx.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    return adx, plus_di, minus_di


def compute_macd(
    close: pd.Series,
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Compute MACD line, Signal line, and Histogram."""
    ema_fast = close.ewm(span=fast, adjust=False).mean()
    ema_slow = close.ewm(span=slow, adjust=False).mean()
    macd = ema_fast - ema_slow
    sig = macd.ewm(span=signal, adjust=False).mean()
    return macd, sig, macd - sig


def compute_obv(df: pd.DataFrame) -> pd.Series:
    """Compute On-Balance Volume (OBV)."""
    direction = np.sign(df["Close"].diff().fillna(0.0))
    return (direction * df["Volume"]).cumsum()


_NSE_LOCK = threading.Lock()
_NSE_SESS: Any = None
_NSE_PRIMED_AT: float = 0.0
_NSE_QUOTE_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def get_nse_session(force_reprime: bool = False, timeout: int = 10) -> Any:
    """Return a shared, cookie-primed curl_cffi (or requests) NSE session."""
    global _NSE_SESS, _NSE_PRIMED_AT
    with _NSE_LOCK:
        now = time.time()
        if _NSE_SESS is None:
            _NSE_SESS = cf_requests.Session(impersonate="chrome") if cf_requests else requests.Session()
        if force_reprime or (now - _NSE_PRIMED_AT > 900.0):
            try:
                _NSE_SESS.get(
                    "https://www.nseindia.com",
                    headers={
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36",
                        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                        "Accept-Language": "en-US,en;q=0.9",
                    },
                    timeout=timeout,
                )
                _NSE_PRIMED_AT = now
            except Exception:
                pass
        return _NSE_SESS


def fetch_nse_live_quote(symbol: str, timeout: int = 8, ttl: float = 20.0) -> dict[str, Any] | None:
    """Fetch near-live NSE equity quote + delivery % via shared curl_cffi session."""
    clean_sym = symbol.strip().upper().replace(".NS", "").replace(".BO", "")
    if not clean_sym or clean_sym.startswith("^"):
        return None

    now = time.time()
    cached = _NSE_QUOTE_CACHE.get(clean_sym)
    if cached and (now - cached[0] <= ttl):
        return cached[1]

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"https://www.nseindia.com/get-quotes/equity?symbol={clean_sym}",
    }
    try:
        sess = get_nse_session(timeout=timeout)
        url = f"https://www.nseindia.com/api/quote-equity?symbol={clean_sym}"
        resp = sess.get(url, headers=headers, timeout=timeout)
        if resp.status_code in (401, 403):
            sess = get_nse_session(force_reprime=True, timeout=timeout)
            resp = sess.get(url, headers=headers, timeout=timeout)
        if resp.status_code != 200:
            return None

        data = resp.json()
        pinfo = data.get("priceInfo") or {}
        intra = pinfo.get("intraDayHighLow") or {}
        meta = data.get("metadata") or {}
        ltp = pinfo.get("lastPrice")
        if ltp is None:
            return None

        deliv_qty = None
        deliv_pct = None
        try:
            t_resp = sess.get(f"{url}&section=trade_info", headers=headers, timeout=timeout)
            if t_resp.status_code == 200:
                dp = (t_resp.json().get("securityWiseDP") or {})
                deliv_qty = dp.get("deliveryQuantity")
                deliv_pct = dp.get("deliveryToTradedQuantity")
        except Exception:
            pass

        out = {
            "symbol": clean_sym,
            "ltp": round(float(ltp), 2),
            "prev_close": pinfo.get("previousClose"),
            "open": pinfo.get("open"),
            "day_high": intra.get("max"),
            "day_low": intra.get("min"),
            "pchange": round(float(pinfo.get("pChange", 0.0)), 2),
            "vwap": pinfo.get("vwap"),
            "delivery_qty": deliv_qty,
            "delivery_pct": deliv_pct,
            "last_update_time": meta.get("lastUpdateTime"),
            "source": "NSE India Live",
        }
        _NSE_QUOTE_CACHE[clean_sym] = (now, out)
        return out
    except Exception:
        return None


def detect_smc_structure(df: pd.DataFrame) -> dict[str, Any]:
    """Detect SMC market structure (BOS, CHoCH, IDM sweep, FVG, Order Blocks, PDH/PDL)."""
    if df is None or len(df) < 20:
        return {
            "structure_bias": "NEUTRAL",
            "bos_level": None,
            "choch_level": None,
            "idm_level": None,
            "idm_swept": False,
            "demand_ob": None,
            "supply_ob": None,
            "fvg_zone": None,
            "pdh_pdl_sweep": "None",
        }

    work = df.tail(90).copy()
    highs = work["High"].values
    lows = work["Low"].values
    opens = work["Open"].values
    closes = work["Close"].values

    swing_highs: list[tuple[int, float]] = []
    swing_lows: list[tuple[int, float]] = []
    for i in range(2, len(work) - 2):
        if highs[i] > highs[i - 1] and highs[i] > highs[i - 2] and highs[i] >= highs[i + 1] and highs[i] >= highs[i + 2]:
            swing_highs.append((i, float(highs[i])))
        if lows[i] < lows[i - 1] and lows[i] < lows[i - 2] and lows[i] <= lows[i + 1] and lows[i] <= lows[i + 2]:
            swing_lows.append((i, float(lows[i])))

    last_close = float(closes[-1])
    last_sh = swing_highs[-1][1] if swing_highs else float(highs[:-1].max())
    prev_sh = swing_highs[-2][1] if len(swing_highs) >= 2 else last_sh
    last_sl = swing_lows[-1][1] if swing_lows else float(lows[:-1].min())
    prev_sl = swing_lows[-2][1] if len(swing_lows) >= 2 else last_sl

    # Body-close BOS / CHoCH evaluation
    bull_bos = last_close > last_sh
    bear_choch = last_close < last_sl and last_sh >= prev_sh
    bear_bos = last_close < last_sl and last_sh < prev_sh

    if bull_bos or (last_sh > prev_sh and last_sl > prev_sl and last_close >= last_sl):
        bias = "BULLISH"
    elif bear_choch or bear_bos or (last_sh < prev_sh and last_sl < prev_sl):
        bias = "BEARISH"
    else:
        bias = "SIDEWAYS"

    # Causal Inducement (IDM): extract pullback pivot strictly BEFORE the sweep-evaluation window [-4:]
    # so a bar never tautologically triggers a sweep against itself.
    idm_level = None
    idm_swept = False
    if len(work) >= 12:
        prior_slice = work.iloc[-20:-4]
        if bias == "BULLISH":
            pb_lows = [
                float(prior_slice["Low"].iloc[k])
                for k in range(1, len(prior_slice) - 1)
                if float(prior_slice["Low"].iloc[k]) < float(prior_slice["Low"].iloc[k - 1])
                and float(prior_slice["Low"].iloc[k]) <= float(prior_slice["Low"].iloc[k + 1])
            ]
            idm_level = round(pb_lows[-1], 2) if pb_lows else round(last_sl, 2)
            idm_swept = any(
                float(lows[-k]) <= idm_level and float(closes[-k]) >= idm_level
                for k in range(1, min(5, len(work)))
            )
        else:
            pb_highs = [
                float(prior_slice["High"].iloc[k])
                for k in range(1, len(prior_slice) - 1)
                if float(prior_slice["High"].iloc[k]) > float(prior_slice["High"].iloc[k - 1])
                and float(prior_slice["High"].iloc[k]) >= float(prior_slice["High"].iloc[k + 1])
            ]
            idm_level = round(pb_highs[-1], 2) if pb_highs else round(last_sh, 2)
            idm_swept = any(
                float(highs[-k]) >= idm_level and float(closes[-k]) <= idm_level
                for k in range(1, min(5, len(work)))
            )

    # Unmitigated 3-candle FVG (>= 0.25 ATR) & impulse-backed Order Block in last 25 bars
    atr_s = compute_atr(work, 14)
    atr_ref = float(atr_s.iloc[-1]) if not atr_s.empty and pd.notna(atr_s.iloc[-1]) else max(1e-4, last_close * 0.015)
    min_fvg_gap = 0.25 * atr_ref

    bull_fvg = None
    bear_fvg = None
    demand_ob = None
    supply_ob = None
    start_k = max(2, len(work) - 25)
    for k in range(start_k, len(work)):
        c1_h, c1_l = float(highs[k - 2]), float(lows[k - 2])
        c3_h, c3_l = float(highs[k]), float(lows[k])
        impulse = abs(float(closes[k - 1]) - float(closes[k - 2]))
        if c3_l > c1_h and (c3_l - c1_h) >= min_fvg_gap and impulse >= 0.8 * atr_ref:
            if lows[k:].min() > c1_h:
                bull_fvg = (round(c1_h, 2), round(c3_l, 2))
                ob_idx = k - 1 if closes[k - 1] < opens[k - 1] else k - 2
                demand_ob = (round(float(lows[ob_idx]), 2), round(float(highs[ob_idx]), 2))
        if c3_h < c1_l and (c1_l - c3_h) >= min_fvg_gap and impulse >= 0.8 * atr_ref:
            if highs[k:].max() < c1_l:
                bear_fvg = (round(c3_h, 2), round(c1_l, 2))
                ob_idx = k - 1 if closes[k - 1] > opens[k - 1] else k - 2
                supply_ob = (round(float(lows[ob_idx]), 2), round(float(highs[ob_idx]), 2))

    # PDH / PDL sweep (IFC liquidity grab on latest bar)
    pdh_pdl_sweep = "None"
    if len(work) >= 2:
        pdh = float(highs[-2])
        pdl = float(lows[-2])
        if float(lows[-1]) < pdl and float(closes[-1]) > pdl:
            pdh_pdl_sweep = f"PDL Sweep Bullish IFC ({round(pdl, 2)})"
        elif float(highs[-1]) > pdh and float(closes[-1]) < pdh:
            pdh_pdl_sweep = f"PDH Sweep Bearish IFC ({round(pdh, 2)})"

    return {
        "structure_bias": bias,
        "bos_level": round(last_sh if bias != "BEARISH" else last_sl, 2),
        "choch_level": round(last_sl if bias == "BULLISH" else last_sh, 2),
        "idm_level": idm_level,
        "idm_swept": idm_swept,
        "demand_ob": demand_ob,
        "supply_ob": supply_ob,
        "fvg_zone": bull_fvg if bias != "BEARISH" else bear_fvg,
        "pdh_pdl_sweep": pdh_pdl_sweep,
    }


def analyze_tech_smc(
    daily_df: pd.DataFrame,
    weekly_df: pd.DataFrame | None = None,
    ltp: float | None = None,
    capital: float = 100000.0,
    risk_pct: float = 2.0,
) -> dict[str, Any]:
    """Compute unified Classical Technical + SMC scorecard (/10) and Entry/SL/Target/Exit plan."""
    close = daily_df["Close"]
    price = float(ltp) if ltp is not None else float(close.iloc[-1])

    dma8 = float(close.rolling(8, min_periods=5).mean().iloc[-1])
    dma20 = float(close.rolling(20, min_periods=10).mean().iloc[-1])
    dma50 = float(close.rolling(50, min_periods=20).mean().iloc[-1])
    dma200 = float(close.rolling(200, min_periods=60).mean().iloc[-1]) if len(close) >= 60 else dma50

    dma20_prev = float(close.rolling(20, min_periods=10).mean().iloc[-5]) if len(close) >= 15 else dma20
    dma50_prev = float(close.rolling(50, min_periods=20).mean().iloc[-5]) if len(close) >= 25 else dma50

    adx_s, pdi_s, ndi_s = compute_adx(daily_df, 14)
    adx = float(adx_s.iloc[-1]) if pd.notna(adx_s.iloc[-1]) else 20.0
    pdi = float(pdi_s.iloc[-1]) if pd.notna(pdi_s.iloc[-1]) else 20.0
    ndi = float(ndi_s.iloc[-1]) if pd.notna(ndi_s.iloc[-1]) else 20.0

    rsi_s = compute_rsi(close, 14)
    d_rsi = float(rsi_s.iloc[-1]) if pd.notna(rsi_s.iloc[-1]) else 50.0
    w_rsi = None
    w_above_50 = True
    if weekly_df is not None and len(weekly_df) >= 15:
        w_rsi_s = compute_rsi(weekly_df["Close"], 14)
        if pd.notna(w_rsi_s.iloc[-1]):
            w_rsi = round(float(w_rsi_s.iloc[-1]), 1)
        w_ema50 = float(weekly_df["Close"].ewm(span=min(50, len(weekly_df)), adjust=False).mean().iloc[-1])
        w_above_50 = float(weekly_df["Close"].iloc[-1]) >= w_ema50

    _, _, macd_hist_s = compute_macd(close)
    macd_hist = float(macd_hist_s.iloc[-1]) if pd.notna(macd_hist_s.iloc[-1]) else 0.0
    macd_rising = len(macd_hist_s) >= 2 and float(macd_hist_s.iloc[-1]) > float(macd_hist_s.iloc[-2])

    obv_s = compute_obv(daily_df)
    obv_rising = len(obv_s) >= 10 and float(obv_s.iloc[-1]) > float(obv_s.iloc[-10])

    atr_s = compute_atr(daily_df, 14)
    atr = float(atr_s.iloc[-1]) if pd.notna(atr_s.iloc[-1]) else price * 0.02

    # Railway-Line check: 20 DMA > 50 DMA and both sloping up in parallel
    if dma20 > dma50 and dma20 > dma20_prev and dma50 > dma50_prev:
        railway = "BULL_RAILWAY"
    elif dma20 < dma50 and dma20 < dma20_prev and dma50 < dma50_prev:
        railway = "BEAR_RAILWAY"
    else:
        railway = "CONSOLIDATING"

    # Market regime classification (ADX)
    if adx < 20:
        regime = "SIDEWAYS_RANGE"
    elif adx > 40 and pdi > ndi:
        regime = "OVEREXTENDED_BULL"
    elif pdi >= ndi:
        regime = "STRONG_TREND_BULL" if adx >= 25 else "TREND_START_BULL"
    else:
        regime = "TREND_BEAR"

    smc = detect_smc_structure(daily_df)
    d_pats = detect_candlestick_patterns(daily_df, lookback=3, require_volume=False)
    bull_pat = next((p for p in reversed(d_pats) if p["bias"] == "LONG"), None)
    bear_pat = next((p for p in reversed(d_pats) if p["bias"] == "SHORT"), None)

    # Technical + SMC Score (/10)
    score = 0.0
    reasons_pro: list[str] = []
    reasons_warn: list[str] = []

    # 1) Multi-Timeframe Trend (0-2.5)
    if w_above_50:
        score += 0.75
        reasons_pro.append("Weekly trend above 50 W-EMA")
    else:
        reasons_warn.append("Weekly close below 50 W-EMA (HTF weak)")
    if price > dma50 and price > dma200:
        score += 1.0
        reasons_pro.append(f"Price above 50 DMA ({round(dma50, 1)}) & 200 DMA ({round(dma200, 1)})")
    else:
        reasons_warn.append(f"Price below 50/200 DMA ({round(dma50, 1)} / {round(dma200, 1)})")
    if railway == "BULL_RAILWAY":
        score += 0.75
        reasons_pro.append("Railway-Line bullish (20 & 50 DMA parallel rising)")

    # 2) ADX Regime (0-2.0)
    if adx >= 20 and pdi > ndi:
        score += 2.0 if adx <= 40 else 1.25
        reasons_pro.append(f"ADX {round(adx, 1)} (+DI {round(pdi, 1)} > -DI {round(ndi, 1)})")
        if adx > 40:
            reasons_warn.append(f"ADX {round(adx, 1)} > 40 overextended (trail tight)")
    elif adx < 20:
        score += 0.75 if d_rsi <= 45 else 0.5
        reasons_warn.append(f"ADX {round(adx, 1)} < 20 (sideways chop — size 60%)")
    else:
        reasons_warn.append(f"Bearish DI (-DI {round(ndi, 1)} > +DI {round(pdi, 1)})")

    # 3) Momentum & OBV (0-2.0)
    if macd_hist > 0 or macd_rising:
        score += 0.75
    if 40 <= d_rsi <= 68:
        score += 0.75
        reasons_pro.append(f"Healthy Daily RSI {round(d_rsi, 1)}")
    elif d_rsi > 72:
        reasons_warn.append(f"Daily RSI {round(d_rsi, 1)} overbought — wait for pullback")
    if obv_rising:
        score += 0.5
        reasons_pro.append("OBV rising (accumulation)")
    else:
        reasons_warn.append("OBV flat/falling")

    # 4) SMC Structure (0-2.5)
    if smc["structure_bias"] == "BULLISH":
        score += 1.25
        reasons_pro.append(f"SMC Bullish structure (BOS > {smc['bos_level']})")
    elif smc["structure_bias"] == "BEARISH":
        reasons_warn.append(f"SMC Bearish structure / CHoCH (< {smc['choch_level']})")
    if smc["idm_swept"] or "Bullish" in smc["pdh_pdl_sweep"]:
        score += 0.75
        reasons_pro.append("Liquidity / IDM swept (institutional trigger)")
    elif smc["structure_bias"] == "BULLISH":
        reasons_warn.append(f"No IDM sweep yet (IDM at {smc['idm_level']})")
    if smc["demand_ob"] or smc["fvg_zone"]:
        score += 0.5

    # 5) Candlestick Trigger (0-1.0)
    if bull_pat:
        score += 1.0
        reasons_pro.append(f"Daily {bull_pat['pattern']} ({bull_pat['vol_ratio']}x vol)")
    elif bear_pat:
        reasons_warn.append(f"Daily {bear_pat['pattern']} bearish warning")

    tech_score = round(min(10.0, score), 2)

    # Entry, Mechanical Stop-Loss, 1:3+ RR Targets & Position Sizing (2% Rule)
    recent_low_10 = float(daily_df["Low"].tail(10).min())
    ob_low = smc["demand_ob"][0] if smc["demand_ob"] else recent_low_10
    raw_sl = min(recent_low_10, ob_low) - 0.25 * atr
    # Keep stop realistic (at least 1.2 ATR away, capped at 8% below price for swing hygiene)
    stop_loss = round(max(price * 0.92, min(raw_sl, price - 1.2 * atr)), 2)
    risk_per_share = max(0.5, round(price - stop_loss, 2))
    target_1 = round(price + 3.0 * risk_per_share, 2)
    target_2 = round(price + 4.5 * risk_per_share, 2)

    risk_budget = capital * (risk_pct / 100.0)
    if adx < 20:
        risk_budget *= 0.6  # 60% size rule in sideways ADX < 20
    qty = int(risk_budget // risk_per_share)

    # Final Action Verdict (Hard Swing Guardrails: above 50/200 DMA, ADX >= 20, OBV rising)
    buy_vetoes: list[str] = []
    if not (price > dma50 and price > dma200):
        buy_vetoes.append("Price below 50/200 DMA")
    if adx < 20:
        buy_vetoes.append(f"ADX {round(adx, 1)} < 20 (sideways chop)")
    if not obv_rising:
        buy_vetoes.append("OBV not rising (no accumulation)")

    if (
        tech_score >= 6.5
        and not buy_vetoes
        and smc["structure_bias"] != "BEARISH"
        and pdi >= ndi
        and d_rsi <= 72
        and not bear_pat
    ):
        action = "BUY"
    elif tech_score >= 4.75 and smc["structure_bias"] != "BEARISH":
        action = "WAIT"
    else:
        action = "AVOID_OR_EXIT"

    trailing_exit = f"Close < 8 DMA (Rs {round(dma8, 2)}) or CHoCH < Rs {smc['choch_level']}"

    return {
        "tech_score": tech_score,
        "action": action,
        "regime": regime,
        "railway": railway,
        "adx": round(adx, 1),
        "plus_di": round(pdi, 1),
        "minus_di": round(ndi, 1),
        "daily_rsi": round(d_rsi, 1),
        "weekly_rsi": w_rsi,
        "dma8": round(dma8, 2),
        "dma20": round(dma20, 2),
        "dma50": round(dma50, 2),
        "dma200": round(dma200, 2),
        "macd_hist": round(macd_hist, 2),
        "obv_rising": obv_rising,
        "smc": smc,
        "bull_pattern": bull_pat["pattern"] if bull_pat else None,
        "bear_pattern": bear_pat["pattern"] if bear_pat else None,
        "entry": round(price, 2),
        "stop_loss": stop_loss,
        "target_1_3rr": target_1,
        "target_2": target_2,
        "rr_ratio": 3.0,
        "qty": qty,
        "risk_rs": round(risk_budget, 0),
        "trailing_exit": trailing_exit,
        "reasons_pro": reasons_pro,
        "reasons_warn": reasons_warn,
    }

