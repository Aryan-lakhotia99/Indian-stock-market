"""Live IPO Data & Document Fetcher (NSE IPO APIs, curl_cffi PDF download, manual_docs fallback)."""

from __future__ import annotations

import hashlib
import json
import os
import sys

try:
    from curl_cffi import requests as cf_requests  # type: ignore
except Exception:
    cf_requests = None

import requests

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)

from ipo_calendar import get_live_ipos


class IPODataFetcher:
    """Discovers live IPOs and retrieves RHP/DRHP/Anchor PDFs with local caching."""

    def __init__(self, base_dir: str | None = None):
        root = base_dir or os.path.abspath(os.path.join(CURRENT_DIR, ".."))
        self.cache_dir = os.path.join(root, "cache")
        self.manual_dir = os.path.join(root, "manual_docs")
        os.makedirs(self.cache_dir, exist_ok=True)
        os.makedirs(self.manual_dir, exist_ok=True)

    def get_upcoming_ipos(self, force_refresh: bool = False) -> list[dict]:
        """Return live/upcoming Indian IPO dictionaries from NSE/Chittorgarh."""
        return [ipo.to_dict() for ipo in get_live_ipos(force_refresh=force_refresh)]

    def find_manual_pdf(self, company_name: str, kind: str = "rhp") -> str | None:
        """Check `manual_docs/` for user-supplied RHP or Anchor PDFs matching company_name."""
        slug = "".join(c for c in company_name.lower() if c.isalnum())
        for fname in os.listdir(self.manual_dir):
            if not fname.lower().endswith(".pdf"):
                continue
            low = "".join(c for c in fname.lower() if c.isalnum())
            if slug and slug[:6] in low:
                is_anchor = "anchor" in low
                if (kind == "anchor" and is_anchor) or (kind != "anchor" and not is_anchor):
                    return os.path.join(self.manual_dir, fname)
        return None

    def download_pdf(self, url: str | None, filename: str) -> str | None:
        """Download and permanently cache a PDF by URL hash (or explicit filename)."""
        if not url:
            return None
        url_hash = hashlib.sha1(url.encode("utf-8")).hexdigest()[:10]
        stem, ext = os.path.splitext(filename)
        path = os.path.join(self.cache_dir, f"{stem}_{url_hash}{ext or '.pdf'}")
        if os.path.exists(path) and os.path.getsize(path) > 1024:
            return path

        try:
            if cf_requests:
                resp = cf_requests.get(url, impersonate="chrome", timeout=45)
            else:
                resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=45)
            resp.raise_for_status()
            if b"%PDF" not in resp.content[:1024]:
                return None
            with open(path, "wb") as f:
                f.write(resp.content)
            return path
        except Exception:
            return None


if __name__ == "__main__":
    print(json.dumps(IPODataFetcher().get_upcoming_ipos(), indent=2))
