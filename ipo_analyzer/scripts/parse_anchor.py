"""Day-0 Anchor Investor PDF Parser & Tier 1/2/3 Institutional Scorer.

Uses pdfplumber + rapidfuzz against config/anchor_tiers.json.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from typing import Any

import pdfplumber
from rapidfuzz import fuzz, process

CONFIG_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "config", "anchor_tiers.json"))


def _load_tiers(config_path: str = CONFIG_PATH) -> dict[str, list[str]]:
    if not os.path.exists(config_path):
        return {"tier_1": [], "tier_2": []}
    with open(config_path, "r", encoding="utf-8") as f:
        return json.load(f)


def _strip_generic(text: str) -> str:
    low = re.sub(r"[^a-z0-9 ]", " ", text.lower())
    stop = {"mutual", "fund", "funds", "india", "limited", "ltd", "pvt", "private", "scheme", "trust", "investment", "capital"}
    return " ".join(w for w in low.split() if w not in stop).strip()


def classify_anchor_investor(name: str, tiers: dict[str, list[str]]) -> str:
    """Fuzzy-match an institutional investor name against Tier 1 / Tier 2 registry."""
    clean = _strip_generic(str(name))
    if not clean:
        return "tier_3"

    for tier_key in ("tier_1", "tier_2"):
        candidates = tiers.get(tier_key, [])
        if not candidates:
            continue
        stripped_map = {_strip_generic(c): c for c in candidates if _strip_generic(c)}
        hit = process.extractOne(clean, list(stripped_map.keys()), scorer=fuzz.token_set_ratio, score_cutoff=85)
        if hit:
            return tier_key
    return "tier_3"


def score_anchor_rows(rows: list[dict[str, Any]], config_path: str = CONFIG_PATH) -> dict[str, Any]:
    """Score parsed anchor rows `[{'name': str, 'amount_cr': float}]` deterministically."""
    if not rows:
        return {"status": "DATA_NOT_PUBLISHED"}

    tiers = _load_tiers(config_path)
    total_amt = sum(max(0.0, float(r.get("amount_cr") or 0.0)) for r in rows)
    if total_amt <= 0:
        return {"status": "DATA_NOT_PUBLISHED"}

    t1_amt = t2_amt = t3_amt = mf_amt = 0.0
    t1_names: list[str] = []
    for r in rows:
        name = str(r.get("name", "")).strip()
        amt = max(0.0, float(r.get("amount_cr") or 0.0))
        tier = classify_anchor_investor(name, tiers)
        if tier == "tier_1":
            t1_amt += amt
            if name not in t1_names:
                t1_names.append(name)
        elif tier == "tier_2":
            t2_amt += amt
        else:
            t3_amt += amt
        if "mutual fund" in name.lower() or " mf" in name.lower():
            mf_amt += amt

    t1_pct = round(t1_amt / total_amt * 100.0, 2)
    t2_pct = round(t2_amt / total_amt * 100.0, 2)
    t3_pct = round(t3_amt / total_amt * 100.0, 2)
    mf_pct = round(mf_amt / total_amt * 100.0, 2)

    if t1_pct >= 50.0 or mf_pct >= 45.0:
        confidence = "HIGH"
    elif t1_pct >= 25.0 or mf_pct >= 25.0:
        confidence = "MODERATE"
    else:
        confidence = "LOW"

    return {
        "total_anchor_size_cr": round(total_amt, 2),
        "investor_count": len(rows),
        "tier_1_pct": t1_pct,
        "tier_2_pct": t2_pct,
        "tier_3_pct": t3_pct,
        "domestic_mf_pct": mf_pct,
        "top_tier_1_investors": t1_names[:10],
        "confidence": confidence,
    }


def parse_anchor(pdf_path: str) -> dict[str, Any]:
    """Extract Anchor Allocation rows from an official BSE/NSE Anchor PDF and grade quality."""
    if not pdf_path or not os.path.exists(pdf_path):
        return {"status": "DATA_NOT_PUBLISHED"}

    parsed_rows: list[dict[str, Any]] = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            for tbl in page.extract_tables() or []:
                for row in tbl:
                    cells = [str(c).strip() if c else "" for c in row]
                    if len(cells) < 2:
                        continue
                    text_cells = [c for c in cells if any(ch.isalpha() for ch in c) and "total" not in c.lower()]
                    num_cells = []
                    for c in cells:
                        cleaned = c.replace(",", "").replace("₹", "").strip()
                        if re.fullmatch(r"\d+(?:\.\d+)?", cleaned):
                            num_cells.append(float(cleaned))
                    if text_cells and num_cells:
                        name = max(text_cells, key=len)
                        amt = num_cells[-1]
                        if amt > 100000.0:
                            amt = amt / 1e7
                        parsed_rows.append({"name": name, "amount_cr": amt})

    return score_anchor_rows(parsed_rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Day-0 Anchor PDF Parser & Tier Scorer")
    parser.add_argument("--path", required=True)
    args = parser.parse_args()
    print(json.dumps(parse_anchor(args.path), indent=2))
