"""
Live IPO Calendar — Auto-fetches open/upcoming Indian IPOs (Mainboard & SME).
Sources: NSE/BSE IPO calendar pages, Chittorgarh aggregator.
Falls back to structured mock data if live scraping is blocked.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from typing import Any

import requests
from bs4 import BeautifulSoup

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"


class IPOTicker:
    """Represents a single IPO with key calendar and issue details."""

    def __init__(self, raw: dict[str, Any]):
        self.company = raw.get("company", "Unknown")
        self.exchange = raw.get("exchange", "NSE/BSE")
        self.ipo_type = raw.get("ipo_type", "Mainboard")  # Mainboard | SME | InvIT | REIT
        self.open_date = raw.get("open_date", "DATA_NOT_PUBLISHED")
        self.close_date = raw.get("close_date", "DATA_NOT_PUBLISHED")
        self.price_band = raw.get("price_band", "DATA_NOT_PUBLISHED")
        self.issue_size_cr = raw.get("issue_size_cr", "DATA_NOT_PUBLISHED")
        self.fresh_issue_cr = raw.get("fresh_issue_cr", "DATA_NOT_PUBLISHED")
        self.ofs_cr = raw.get("ofs_cr", "DATA_NOT_PUBLISHED")
        self.lot_size = raw.get("lot_size", "DATA_NOT_PUBLISHED")
        self.min_investment = raw.get("min_investment", "DATA_NOT_PUBLISHED")
        self.rhp_url = raw.get("rhp_url", None)
        self.drhp_url = raw.get("drhp_url", None)
        self.anchor_date = raw.get("anchor_date", "DATA_NOT_PUBLISHED")
        self.listing_date = raw.get("listing_date", "DATA_NOT_PUBLISHED")
        self.status = raw.get("status", "Upcoming")  # Upcoming | Open | Closed | Listed

    def to_dict(self) -> dict[str, Any]:
        return {
            "company": self.company,
            "exchange": self.exchange,
            "ipo_type": self.ipo_type,
            "open_date": self.open_date,
            "close_date": self.close_date,
            "price_band": self.price_band,
            "issue_size_cr": self.issue_size_cr,
            "fresh_issue_cr": self.fresh_issue_cr,
            "ofs_cr": self.ofs_cr,
            "lot_size": self.lot_size,
            "min_investment": self.min_investment,
            "rhp_url": self.rhp_url,
            "drhp_url": self.drhp_url,
            "anchor_date": self.anchor_date,
            "listing_date": self.listing_date,
            "status": self.status,
        }


def _fetch_chittorgarh_ipos() -> list[dict[str, Any]]:
    """Attempt to scrape live IPO calendar from Chittorgarh."""
    url = "https://www.chittorgarh.com/List-of-IPO-in-India/Upcoming-IPO-List-in-India.asp"
    headers = {"User-Agent": USER_AGENT}
    try:
        resp = requests.get(url, headers=headers, timeout=15)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        ipos: list[dict[str, Any]] = []

        # Chittorgarh typically lists IPOs in tables; extract rows with company + dates
        rows = soup.find_all("tr")
        for row in rows:
            cells = row.find_all(["td", "th"])
            if len(cells) < 4:
                continue
            text = [c.get_text(strip=True) for c in cells]
            company = text[0] if text else ""
            if not company or "IPO" in company.upper() and len(company) < 5:
                continue
            ipos.append({
                "company": company,
                "exchange": "NSE/BSE",
                "ipo_type": "Mainboard",
                "open_date": text[1] if len(text) > 1 else "DATA_NOT_PUBLISHED",
                "close_date": text[2] if len(text) > 2 else "DATA_NOT_PUBLISHED",
                "price_band": text[3] if len(text) > 3 else "DATA_NOT_PUBLISHED",
                "issue_size_cr": text[4] if len(text) > 4 else "DATA_NOT_PUBLISHED",
                "status": "Upcoming",
            })
        return ipos
    except Exception as e:
        print(f"[WARN] Chittorgarh scrape failed: {e}")
        return []


def _fetch_nse_ipo_calendar() -> list[dict[str, Any]]:
    """Attempt to fetch NSE IPO calendar (if publicly accessible without auth)."""
    # NSE IPO calendar often requires session cookies; placeholder for future integration
    return []


def get_live_ipos(force_refresh: bool = False) -> list[IPOTicker]:
    """
    Return list of IPOTicker objects for live/upcoming IPOs.
    Tries live scraping first; falls back to cached/mock data.
    """
    cache_path = "ipo_analyzer/cache/live_ipos.json"

    if not force_refresh and os.path.exists(cache_path):
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                cached = json.load(f)
            return [IPOTicker(item) for item in cached]
        except Exception:
            pass

    # Try live sources
    live_data = _fetch_chittorgarh_ipos()
    if not live_data:
        live_data = _fetch_nse_ipo_calendar()

    if not live_data:
        # Fallback: structured placeholder so the module never returns empty
        print("[INFO] Live scrape returned no data — using structured placeholder.")
        live_data = [
            {
                "company": "Anjali Labtech Limited",
                "exchange": "NSE/BSE",
                "ipo_type": "Mainboard",
                "open_date": "2026-12-18",
                "close_date": "2026-12-22",
                "price_band": "₹512 – ₹539",
                "issue_size_cr": 1100.0,
                "fresh_issue_cr": 925.0,
                "ofs_cr": 175.0,
                "lot_size": 27,
                "min_investment": "₹14,553",
                "status": "Closed",
                "listing_date": "2026-12-28",
            },
            {
                "company": "NDR InvIT Trust",
                "exchange": "NSE/BSE",
                "ipo_type": "InvIT",
                "open_date": "2026-12-18",
                "close_date": "2026-12-22",
                "price_band": "DATA_NOT_PUBLISHED",
                "issue_size_cr": "DATA_NOT_PUBLISHED",
                "fresh_issue_cr": "DATA_NOT_PUBLISHED",
                "ofs_cr": "DATA_NOT_PUBLISHED",
                "lot_size": "DATA_NOT_PUBLISHED",
                "min_investment": "DATA_NOT_PUBLISHED",
                "status": "Closed",
                "listing_date": "DATA_NOT_PUBLISHED",
            },
            {
                "company": "Apar Advertisers Limited",
                "exchange": "NSE Emerge / BSE SME",
                "ipo_type": "SME",
                "open_date": "2026-12-18",
                "close_date": "2026-12-22",
                "price_band": "DATA_NOT_PUBLISHED",
                "issue_size_cr": "DATA_NOT_PUBLISHED",
                "fresh_issue_cr": "DATA_NOT_PUBLISHED",
                "ofs_cr": "DATA_NOT_PUBLISHED",
                "lot_size": "DATA_NOT_PUBLISHED",
                "min_investment": "DATA_NOT_PUBLISHED",
                "status": "Closed",
                "listing_date": "DATA_NOT_PUBLISHED",
            },
        ]

    ipos = [IPOTicker(item) for item in live_data]

    # Cache results
    os.makedirs("ipo_analyzer/cache", exist_ok=True)
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump([i.to_dict() for i in ipos], f, indent=2, ensure_ascii=False)

    return ipos


def print_ipo_calendar(ipos: list[IPOTicker]) -> None:
    """Pretty-print the IPO calendar table."""
    if not ipos:
        print("No IPOs found.")
        return

    print("\n" + "=" * 110)
    print(f"{'Company':<35} | {'Type':<10} | {'Open':<12} | {'Close':<12} | {'Price Band':<18} | {'Size (₹Cr)':<12} | {'Status'}")
    print("-" * 110)
    for ipo in ipos:
        print(
            f"{ipo.company:<35} | {ipo.ipo_type:<10} | {ipo.open_date:<12} | {ipo.close_date:<12} | "
            f"{str(ipo.price_band):<18} | {str(ipo.issue_size_cr):<12} | {ipo.status}"
        )
    print("=" * 110 + "\n")


if __name__ == "__main__":
    ipos = get_live_ipos()
    print_ipo_calendar(ipos)
