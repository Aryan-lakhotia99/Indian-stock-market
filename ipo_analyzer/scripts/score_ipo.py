"""Deterministic 100-Point Econometric IPO Rubric & Verdict Engine (Zero GMP Reliance).

Separates Mainboard vs. SME scoring and weights QIB demand, Anchor Tier-1 %,
Fresh Issue %, Valuation Discount vs Peers, Profitability/OCF, and SME Liquidity Risk.
"""

from __future__ import annotations

import argparse
import json
import math
from typing import Any


def score_ipo(payload: dict[str, Any]) -> dict[str, Any]:
    """Compute 0-100 IPO conviction score and deterministic APPLY / WAIT / NEUTRAL / AVOID verdict."""
    ipo_type = str(payload.get("ipo_type", "Mainboard")).upper()
    is_sme = "SME" in ipo_type

    fin = payload.get("financials") or {}
    anchor = payload.get("anchor_score") or {}
    sub = payload.get("subscription") or {}
    sme_res = payload.get("sme_risk") or {}

    score = 0.0
    reasons_pro: list[str] = []
    reasons_risk: list[str] = []
    vetoes: list[str] = []

    # 1. Institutional Demand — QIB x (0-25 pts)
    qib_x = sub.get("qib_x")
    if isinstance(qib_x, (int, float)):
        qib_pts = min(25.0, round(math.log1p(max(0.0, qib_x)) * 6.5, 1))
        score += qib_pts
        if qib_x >= 10.0:
            reasons_pro.append(f"Strong QIB demand ({qib_x:.1f}x)")
        elif not is_sme and qib_x < 2.0:
            vetoes.append(f"Weak QIB demand ({qib_x:.2f}x < 2.0x)")
    else:
        score += 10.0
        reasons_risk.append("QIB subscription DATA_NOT_PUBLISHED (wait for Day 3)")

    # 2. Anchor Quality — Tier 1 & Domestic MF % (0-25 pts)
    if anchor and anchor.get("status") != "DATA_NOT_PUBLISHED":
        t1_pct = float(anchor.get("tier_1_pct") or 0.0)
        mf_pct = float(anchor.get("domestic_mf_pct") or 0.0)
        anc_pts = min(25.0, round((t1_pct * 0.25) + (mf_pct * 0.15), 1))
        score += anc_pts
        if t1_pct >= 50.0 or mf_pct >= 45.0:
            reasons_pro.append(f"High Tier-1/MF anchor backing (T1 {t1_pct:.1f}%, MF {mf_pct:.1f}%)")
        elif t1_pct < 15.0 and mf_pct < 15.0:
            reasons_risk.append(f"Low Tier-1 anchor conviction (T1 {t1_pct:.1f}%, MF {mf_pct:.1f}%)")
    else:
        score += 8.0
        reasons_risk.append("Anchor book DATA_NOT_PUBLISHED")

    # 3. Issue Structure — Fresh Issue vs OFS % (0-15 pts)
    ofs_pct = payload.get("ofs_pct")
    if isinstance(ofs_pct, (int, float)):
        fresh_pct = max(0.0, 100.0 - ofs_pct)
        score += round((fresh_pct / 100.0) * 15.0, 1)
        if (not is_sme and ofs_pct > 75.0) or (is_sme and ofs_pct > 30.0):
            vetoes.append(f"High OFS exit ({ofs_pct:.1f}%)")
    else:
        score += 7.5

    # 4. Fundamentals & Cash Conversion (0-20 pts)
    rev_cagr = fin.get("rev_cagr_pct")
    pat_margin = fin.get("pat_margin_pct")
    ocf_pat = fin.get("ocf_to_pat")
    if isinstance(rev_cagr, (int, float)) and rev_cagr > 15.0:
        score += 7.0
        reasons_pro.append(f"Strong Revenue CAGR ({rev_cagr:.1f}%)")
    elif isinstance(rev_cagr, (int, float)) and rev_cagr > 0:
        score += 4.0
    if isinstance(pat_margin, (int, float)):
        if pat_margin >= 10.0:
            score += 7.0
        elif pat_margin > 0:
            score += 3.5
        else:
            vetoes.append("Negative PAT margin")
    if isinstance(ocf_pat, (int, float)):
        if ocf_pat >= 0.8:
            score += 6.0
        elif ocf_pat < 0.6:
            vetoes.append(f"Weak OCF/PAT cash conversion ({ocf_pat:.2f} < 0.60)")
        else:
            score += 3.0

    # 5. Valuation Discount vs Peers (0-15 pts)
    val_disc = payload.get("val_discount_pct")
    if isinstance(val_disc, (int, float)):
        if val_disc >= 15.0:
            score += 15.0
            reasons_pro.append(f"Attractive {val_disc:.1f}% valuation discount vs peers")
        elif val_disc >= 0.0:
            score += 9.0
        elif val_disc <= -30.0:
            score += 2.0
            reasons_risk.append(f"Expensive valuation ({val_disc:.1f}% vs peers)")
        else:
            score += 5.0
    else:
        score += 7.5

    if is_sme and isinstance(sme_res.get("risk_score"), (int, float)):
        sme_risk_val = float(sme_res["risk_score"])
        if sme_risk_val >= 70.0:
            vetoes.append(f"SME High Risk Score ({sme_risk_val}/100)")
        score = max(0.0, score - sme_risk_val * 0.20)

    final_score = round(min(100.0, max(0.0, score)), 1)

    if vetoes or final_score < 45.0:
        verdict = "AVOID"
    elif final_score >= 70.0 and isinstance(qib_x, (int, float)):
        verdict = "APPLY" if not is_sme else "APPLY_WITH_CAUTION (SME)"
    elif final_score >= 60.0 and not isinstance(qib_x, (int, float)):
        verdict = "WAIT_FOR_DAY_3_QIB"
    else:
        verdict = "NEUTRAL"

    return {
        "score_100": final_score,
        "verdict": verdict,
        "ipo_type": "SME" if is_sme else "Mainboard",
        "vetoes": vetoes,
        "pros": reasons_pro,
        "risks": reasons_risk,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Deterministic Econometric IPO Scorer")
    parser.add_argument("--json", required=True)
    args = parser.parse_args()
    with open(args.json, "r", encoding="utf-8") as f:
        data = json.load(f)
    print(json.dumps(score_ipo(data), indent=2))
