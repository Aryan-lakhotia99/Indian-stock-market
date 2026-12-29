"""
SME IPO Risk Scanner — Stricter risk evaluation for SME (NSE Emerge / BSE SME) issues.

Evaluates SME IPOs on:
1. Promoter holding pre/post issue (>75% = high promoter control risk)
2. Public float size (< ₹50 Cr = thin liquidity risk)
3. Issue size (very small issues = manipulation risk)
4. Company age / track record (< 3 years = limited history)
5. Profitability track record (loss-making = speculative)
6. Minimum ticket size (SMEs: ~₹1.2L–₹1.5L per lot)
7. Post-listing lower-circuit / thin-volume risk

Output: Risk Score (0–100) + Verdict (Apply with Caution / Avoid / Neutral)
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any


@dataclass
class SMEIssue:
    company: str
    exchange: str  # NSE Emerge | BSE SME
    issue_size_cr: float
    promoter_holding_pre_pct: float
    promoter_holding_post_pct: float
    public_float_cr: float
    company_age_years: float
    is_profitable: bool
    lot_size_shares: int
    price_band_low: float
    price_band_high: float
    min_ticket_inr: float
    o_f_s_pct: float = 0.0


def compute_sme_risk_score(issue: SMEIssue) -> dict[str, Any]:
    """
    Compute a deterministic risk score (0 = lowest risk, 100 = highest risk)
    for SME IPOs. Heavier weights on liquidity and promoter control.
    """
    score = 0.0
    flags: list[str] = []

    # 1. Promoter holding post-issue (>75% = high control, low public float)
    if issue.promoter_holding_post_pct >= 75:
        score += 25
        flags.append(f"Promoter holding {issue.promoter_holding_post_pct:.1f}% post-issue (≥75% — high control risk)")
    elif issue.promoter_holding_post_pct >= 60:
        score += 15
        flags.append(f"Promoter holding {issue.promoter_holding_post_pct:.1f}% post-issue (elevated)")
    else:
        score += 5
        flags.append(f"Promoter holding {issue.promoter_holding_post_pct:.1f}% post-issue (reasonable)")

    # 2. Public float size (< ₹50 Cr = thin liquidity)
    if issue.public_float_cr < 50:
        score += 20
        flags.append(f"Public float ₹{issue.public_float_cr:.1f} Cr (< ₹50 Cr — thin liquidity risk)")
    elif issue.public_float_cr < 100:
        score += 10
        flags.append(f"Public float ₹{issue.public_float_cr:.1f} Cr (moderate liquidity)")
    else:
        score += 2
        flags.append(f"Public float ₹{issue.public_float_cr:.1f} Cr (adequate liquidity)")

    # 3. Issue size (very small = manipulation / operator risk)
    if issue.issue_size_cr < 20:
        score += 15
        flags.append(f"Issue size ₹{issue.issue_size_cr:.1f} Cr (< ₹20 Cr — micro-cap SME risk)")
    elif issue.issue_size_cr < 50:
        score += 8
        flags.append(f"Issue size ₹{issue.issue_size_cr:.1f} Cr (small SME issue)")
    else:
        score += 2
        flags.append(f"Issue size ₹{issue.issue_size_cr:.1f} Cr (adequate size)")

    # 4. Company age (< 3 years = limited track record)
    if issue.company_age_years < 3:
        score += 15
        flags.append(f"Company age {issue.company_age_years:.1f} years (< 3 years — limited track record)")
    elif issue.company_age_years < 5:
        score += 8
        flags.append(f"Company age {issue.company_age_years:.1f} years (moderate track record)")
    else:
        score += 2
        flags.append(f"Company age {issue.company_age_years:.1f} years (established)")

    # 5. Profitability (loss-making = speculative)
    if not issue.is_profitable:
        score += 15
        flags.append("Not currently profitable (speculative SME)")
    else:
        score += 3
        flags.append("Profitable (positive earnings track record)")

    # 6. Minimum ticket size (SMEs typically ₹1.2L–₹1.5L per lot — high entry barrier)
    if issue.min_ticket_inr >= 150000:
        score += 10
        flags.append(f"Min ticket ₹{issue.min_ticket_inr:,.0f} (high SME entry barrier)")
    elif issue.min_ticket_inr >= 100000:
        score += 5
        flags.append(f"Min ticket ₹{issue.min_ticket_inr:,.0f} (moderate entry barrier)")
    else:
        score += 1
        flags.append(f"Min ticket ₹{issue.min_ticket_inr:,.0f} (accessible entry)")

    # 7. High OFS % (>30% = promoter exit risk)
    if issue.o_f_s_pct > 30:
        score += 10
        flags.append(f"OFS {issue.o_f_s_pct:.1f}% (>30% — significant promoter exit)")
    elif issue.o_f_s_pct > 15:
        score += 5
        flags.append(f"OFS {issue.o_f_s_pct:.1f}% (moderate promoter exit)")
    else:
        score += 1
        flags.append(f"OFS {issue.o_f_s_pct:.1f}% (low promoter exit)")

    # Normalize raw 110-pt sum cleanly onto 0-100 scale
    score = min(100.0, round(score * (100.0 / 110.0), 1))

    # Verdict thresholds
    if score >= 70:
        verdict = "AVOID"
    elif score >= 45:
        verdict = "APPLY_WITH_CAUTION"
    else:
        verdict = "NEUTRAL"

    return {
        "company": issue.company,
        "exchange": issue.exchange,
        "risk_score": score,
        "verdict": verdict,
        "flags": flags,
        "min_ticket_inr": issue.min_ticket_inr,
        "issue_size_cr": issue.issue_size_cr,
    }


def print_sme_report(result: dict[str, Any]) -> None:
    """Pretty-print the SME risk report."""
    print("\n" + "=" * 100)
    print(f"SME IPO RISK SCAN — {result['company']} ({result['exchange']})")
    print("-" * 100)
    print(f"Risk Score: {result['risk_score']} / 100")
    print(f"Verdict:    {result['verdict']}")
    print(f"Issue Size: ₹{result['issue_size_cr']} Cr | Min Ticket: ₹{result['min_ticket_inr']:,.0f}")
    print("-" * 100)
    print("Risk Factors:")
    for flag in result["flags"]:
        print(f"  • {flag}")
    print("=" * 100 + "\n")


if __name__ == "__main__":
    # Example SME issue for demonstration
    example = SMEIssue(
        company="Apar Advertisers Limited",
        exchange="NSE Emerge / BSE SME",
        issue_size_cr=25.0,
        promoter_holding_pre_pct=85.0,
        promoter_holding_post_pct=78.0,
        public_float_cr=35.0,
        company_age_years=4.5,
        is_profitable=True,
        lot_size_shares=4000,
        price_band_low=150.0,
        price_band_high=175.0,
        min_ticket_inr=140000.0,
        o_f_s_pct=10.0,
    )
    result = compute_sme_risk_score(example)
    print_sme_report(result)
