"""Live Indian IPO Calendar — NSE Live IPO APIs + curl_cffi Chittorgarh Fallback.

Uses TTL-governed SQLite/JSON cache (15 min when open IPOs exist, 6h otherwise).
Never returns silent fake mock IPOs if live feeds are unreachable.
"""

from __future__ import annotations

import json
import os
import sys
import time
from typing import Any

from bs4 import BeautifulSoup

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)
SCRIPTS_DIR = os.path.join(ROOT_DIR, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

try:
    from curl_cffi import requests as cf_requests  # type: ignore
except Exception:
    cf_requests = None

from common import get_nse_session


class IPOTicker:
    """Represents a single Indian IPO with calendar, price band, and status metadata."""

    def __init__(self, raw: dict[str, Any]):
        self.company = raw.get("company", "Unknown")
        self.symbol = raw.get("symbol", "")
        self.exchange = raw.get("exchange", "NSE/BSE")
        self.ipo_type = raw.get("ipo_type", "Mainboard")
        self.open_date = raw.get("open_date", "DATA_NOT_PUBLISHED")
        self.close_date = raw.get("close_date", "DATA_NOT_PUBLISHED")
        self.price_band = raw.get("price_band", "DATA_NOT_PUBLISHED")
        self.issue_size_cr = raw.get("issue_size_cr", "DATA_NOT_PUBLISHED")
        self.lot_size = raw.get("lot_size", "DATA_NOT_PUBLISHED")
        self.rhp_url = raw.get("rhp_url")
        self.anchor_url = raw.get("anchor_url")
        self.subscription = raw.get("subscription", {})
        self.status = raw.get("status", "DATA_NOT_PUBLISHED")

    def to_dict(self) -> dict[str, Any]:
        return {
            "company": self.company,
            "symbol": self.symbol,
            "exchange": self.exchange,
            "ipo_type": self.ipo_type,
            "open_date": self.open_date,
            "close_date": self.close_date,
            "price_band": self.price_band,
            "issue_size_cr": self.issue_size_cr,
            "lot_size": self.lot_size,
            "rhp_url": self.rhp_url,
            "anchor_url": self.anchor_url,
            "subscription": self.subscription,
            "status": self.status,
        }


def _fetch_nse_ipo_calendar() -> list[dict[str, Any]]:
    """Fetch live current & upcoming IPOs from NSE official APIs via curl_cffi."""
    sess = get_nse_session()
    headers = {
        "Referer": "https://www.nseindia.com/market-data/all-upcoming-issues-ipo",
        "Accept": "application/json",
    }
    items: list[dict[str, Any]] = []
    for status_lbl, url in [
        ("Open/Current", "https://www.nseindia.com/api/ipo-current-issue"),
        ("Upcoming", "https://www.nseindia.com/api/ipo-upcoming-issues"),
    ]:
        try:
            r = sess.get(url, headers=headers, timeout=12)
            if r.status_code in (401, 403):
                sess = get_nse_session(force_reprime=True)
                r = sess.get(url, headers=headers, timeout=12)
            if r.status_code != 200:
                continue
            payload = r.json()
            rows = payload if isinstance(payload, list) else payload.get("data", [])
            for row in rows:
                name = row.get("companyName") or row.get("symbol") or ""
                if not name:
                    continue
                series = str(row.get("series") or "").upper()
                is_sme = series in ("SM", "ST") or "SME" in str(row.get("issueType", "")).upper()
                items.append({
                    "company": name.strip(),
                    "symbol": str(row.get("symbol") or "").strip(),
                    "exchange": "NSE Emerge" if is_sme else "NSE/BSE",
                    "ipo_type": "SME" if is_sme else "Mainboard",
                    "open_date": row.get("issueStartDate") or "DATA_NOT_PUBLISHED",
                    "close_date": row.get("issueEndDate") or "DATA_NOT_PUBLISHED",
                    "price_band": row.get("issuePrice") or "DATA_NOT_PUBLISHED",
                    "issue_size_cr": row.get("issueSize") or "DATA_NOT_PUBLISHED",
                    "status": row.get("status") or status_lbl,
                    "subscription": {
                        "total_x": row.get("noOfTime"),
                    },
                })
        except Exception:
            continue
    return items


def _fetch_chittorgarh_ipos() -> list[dict[str, Any]]:
    """Fallback scrape via curl_cffi (Chrome TLS) on Chittorgarh IPO dashboard."""
    if not cf_requests:
        return []
    url = "https://www.chittorgarh.com/report/ipo-in-india-list-main-board-sme/82/"
    try:
        resp = cf_requests.get(url, impersonate="chrome", timeout=15)
        if resp.status_code != 200:
            return []
        soup = BeautifulSoup(resp.text, "lxml")
        ipos: list[dict[str, Any]] = []
        for table in soup.find_all("table"):
            for tr in table.find_all("tr")[1:]:
                tds = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
                if len(tds) < 4 or not tds[0]:
                    continue
                is_sme = "SME" in " ".join(tds).upper()
                ipos.append({
                    "company": tds[0],
                    "exchange": "NSE Emerge / BSE SME" if is_sme else "NSE/BSE",
                    "ipo_type": "SME" if is_sme else "Mainboard",
                    "open_date": tds[1] if len(tds) > 1 else "DATA_NOT_PUBLISHED",
                    "close_date": tds[2] if len(tds) > 2 else "DATA_NOT_PUBLISHED",
                    "price_band": tds[3] if len(tds) > 3 else "DATA_NOT_PUBLISHED",
                    "issue_size_cr": tds[4] if len(tds) > 4 else "DATA_NOT_PUBLISHED",
                    "status": "Live/Upcoming",
                })
        return ipos
    except Exception:
        return []


def get_live_ipos(force_refresh: bool = False, ttl_seconds: int = 900) -> list[IPOTicker]:
    """Fetch live/upcoming IPOs with TTL-governed cache; never injects fake mocks."""
    cache_dir = os.path.join(ROOT_DIR, "ipo_analyzer", "cache")
    cache_path = os.path.join(cache_dir, "live_ipos.json")

    if not force_refresh and os.path.exists(cache_path):
        try:
            age = time.time() - os.path.getmtime(cache_path)
            if age <= ttl_seconds:
                with open(cache_path, "r", encoding="utf-8") as f:
                    cached = json.load(f)
                if isinstance(cached, list) and cached:
                    return [IPOTicker(item) for item in cached]
        except Exception:
            pass

    live_data = _fetch_nse_ipo_calendar()
    if not live_data:
        live_data = _fetch_chittorgarh_ipos()

    if live_data:
        os.makedirs(cache_dir, exist_ok=True)
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(live_data, f, indent=2, ensure_ascii=False)

    return [IPOTicker(item) for item in live_data]


def print_ipo_calendar(ipos: list[IPOTicker]) -> None:
    """Pretty-print the IPO calendar table."""
    if not ipos:
        print("DATA_NOT_PUBLISHED: No live IPO rows returned from NSE/Chittorgarh.")
        return
    print("\n" + "=" * 116)
    print(f"{'Company':<36} | {'Type':<10} | {'Open':<13} | {'Close':<13} | {'Price Band':<16} | {'Size':<10} | {'Status'}")
    print("-" * 116)
    for ipo in ipos:
        print(
            f"{ipo.company[:35]:<36} | {ipo.ipo_type:<10} | {str(ipo.open_date)[:13]:<13} | "
            f"{str(ipo.close_date)[:13]:<13} | {str(ipo.price_band)[:16]:<16} | {str(ipo.issue_size_cr)[:10]:<10} | {ipo.status}"
        )
    print("=" * 116 + "\n")


if __name__ == "__main__":
    print_ipo_calendar(get_live_ipos())
