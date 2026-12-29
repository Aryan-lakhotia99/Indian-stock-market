"""Institutional Indian Market Data Store & Bulk Exchange Feed Adapters.

Provides zero-key access to:
- NSE Delivery % & Turnover (`sec_bhavdata_full_{DDMMYYYY}.csv`)
- NSE FII/DII Cash (`fiidiiTradeReact`) & F&O Participant OI (`fao_participant_oi_{DDMMYYYY}.csv`)
- India VIX & Regime Risk Scaling (`clip(15 / VIX, 0.4, 1.25)`)
- NSE Live IPO Endpoints (`/api/ipo-current-issue`, `/api/ipo-upcoming-issues`, `/api/ipo-bid-details`)
- SQLite TTL-governed cache (`data_cache/market_store.db`)
"""

from __future__ import annotations

import datetime as dt
import io
import json
import os
import sqlite3
import time
from typing import Any

import numpy as np
import pandas as pd
import yfinance as yf

from common import get_nse_session

DB_PATH = os.path.join("data_cache", "market_store.db")


def _get_conn(db_path: str = DB_PATH) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS kv_cache (
            cache_key TEXT PRIMARY KEY,
            payload TEXT NOT NULL,
            fetched_at REAL NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def cache_get(key: str, ttl_seconds: float, db_path: str = DB_PATH) -> Any | None:
    try:
        conn = _get_conn(db_path)
        row = conn.execute("SELECT payload, fetched_at FROM kv_cache WHERE cache_key = ?", (key,)).fetchone()
        conn.close()
        if not row:
            return None
        payload, ts = row
        if time.time() - float(ts) > ttl_seconds:
            return None
        return json.loads(payload)
    except Exception:
        return None


def cache_set(key: str, value: Any, db_path: str = DB_PATH) -> None:
    try:
        conn = _get_conn(db_path)
        conn.execute(
            "INSERT OR REPLACE INTO kv_cache (cache_key, payload, fetched_at) VALUES (?, ?, ?)",
            (key, json.dumps(value, default=str), time.time()),
        )
        conn.commit()
        conn.close()
    except Exception:
        pass


def fetch_india_vix(ttl: float = 300.0) -> dict[str, Any]:
    """Fetch India VIX from NSE allIndices (or Yahoo ^INDIAVIX fallback) + regime scaling."""
    cached = cache_get("india_vix", ttl)
    if cached:
        return cached

    vix_val = None
    src = "fallback"
    try:
        sess = get_nse_session()
        resp = sess.get(
            "https://www.nseindia.com/api/allIndices",
            headers={"Referer": "https://www.nseindia.com/", "Accept": "application/json"},
            timeout=10,
        )
        if resp.status_code == 200:
            for item in resp.json().get("data", []):
                if str(item.get("index", "")).upper() == "INDIA VIX":
                    vix_val = float(item.get("last"))
                    src = "NSE Live"
                    break
    except Exception:
        pass

    if vix_val is None:
        try:
            hist = yf.Ticker("^INDIAVIX").history(period="5d", interval="1d")
            if hist is not None and not hist.empty:
                vix_val = float(hist["Close"].iloc[-1])
                src = "Yahoo ^INDIAVIX"
        except Exception:
            pass

    if vix_val is None or vix_val <= 0:
        return {"vix": None, "regime": "UNKNOWN", "risk_scale": 1.0, "source": "unavailable"}

    if vix_val < 12.0:
        regime = "COMPRESSED"
    elif vix_val <= 18.0:
        regime = "NORMAL"
    elif vix_val <= 25.0:
        regime = "ELEVATED"
    else:
        regime = "PANIC"

    risk_scale = round(float(np.clip(15.0 / vix_val, 0.40, 1.25)), 3)
    out = {"vix": round(vix_val, 2), "regime": regime, "risk_scale": risk_scale, "source": src}
    cache_set("india_vix", out)
    return out


def fetch_nse_delivery_bhavcopy(trade_date: dt.date | None = None) -> pd.DataFrame:
    """Fetch full NSE Equity Bhavcopy with Delivery Qty & Delivery % (`sec_bhavdata_full`)."""
    d = trade_date or dt.date.today()
    for offset in range(5):
        cand = d - dt.timedelta(days=offset)
        if cand.weekday() >= 5:
            continue
        ddmmyyyy = cand.strftime("%d%m%Y")
        url = f"https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{ddmmyyyy}.csv"
        try:
            sess = get_nse_session()
            resp = sess.get(url, headers={"Referer": "https://www.nseindia.com/"}, timeout=15)
            if resp.status_code == 200 and "SYMBOL" in resp.text[:300]:
                df = pd.read_csv(io.StringIO(resp.text))
                df.columns = [str(c).strip() for c in df.columns]
                if "SERIES" in df.columns:
                    df = df[df["SERIES"].astype(str).str.strip() == "EQ"].copy()
                for col in ("TTL_TRD_QNTY", "DELIV_QTY", "DELIV_PER", "CLOSE_PRICE", "TURNOVER_LACS"):
                    if col in df.columns:
                        df[col] = pd.to_numeric(df[col], errors="coerce")
                df["TRADE_DATE"] = cand.isoformat()
                return df
        except Exception:
            continue
    return pd.DataFrame()


def fetch_fii_dii_summary(ttl: float = 1800.0) -> dict[str, Any]:
    """Fetch daily FII/DII Cash net flows from NSE `fiidiiTradeReact`."""
    cached = cache_get("nse_fiidii_cash", ttl)
    if cached:
        return cached
    try:
        sess = get_nse_session()
        resp = sess.get(
            "https://www.nseindia.com/api/fiidiiTradeReact",
            headers={"Referer": "https://www.nseindia.com/reports/fii-dii", "Accept": "application/json"},
            timeout=10,
        )
        if resp.status_code == 200:
            rows = resp.json()
            out = {"rows": rows, "source": "NSE fiidiiTradeReact"}
            cache_set("nse_fiidii_cash", out)
            return out
    except Exception:
        pass
    return {"rows": [], "source": "unavailable"}


def fetch_nse_ipo_feeds(ttl: float = 900.0) -> dict[str, Any]:
    """Fetch live NSE current, upcoming, and bid-detail IPO feeds."""
    cached = cache_get("nse_ipo_feeds", ttl)
    if cached:
        return cached

    sess = get_nse_session()
    headers = {"Referer": "https://www.nseindia.com/market-data/all-upcoming-issues-ipo", "Accept": "application/json"}
    out: dict[str, Any] = {"current": [], "upcoming": [], "source": "NSE IPO API"}
    for key, ep in [
        ("current", "https://www.nseindia.com/api/ipo-current-issue"),
        ("upcoming", "https://www.nseindia.com/api/ipo-upcoming-issues"),
    ]:
        try:
            r = sess.get(ep, headers=headers, timeout=12)
            if r.status_code in (401, 403):
                sess = get_nse_session(force_reprime=True)
                r = sess.get(ep, headers=headers, timeout=12)
            if r.status_code == 200:
                data = r.json()
                out[key] = data if isinstance(data, list) else data.get("data", [])
        except Exception:
            pass
    if out["current"] or out["upcoming"]:
        cache_set("nse_ipo_feeds", out)
    return out
